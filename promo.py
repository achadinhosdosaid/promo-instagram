"""Promoções no Instagram: gera artes, publica e atualiza a página da bio.

python promo.py simular    cria artes e legendas em simulacao/ (não publica)
python promo.py preparar   gera a arte do próximo produto da fila
python promo.py publicar   publica no Instagram o produto preparado
"""
import hashlib, html, io, json, os, re, sys, time
from datetime import date, datetime
from importlib.metadata import files as arquivos_do_pacote
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont, ImageOps

RAIZ = Path(__file__).resolve().parent
ARTES = RAIZ / "docs" / "artes"
ESTADO = RAIZ / "estado.json"
ATUAL = RAIZ / "atual.json"
CONFIG = json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))
API = "https://graph.instagram.com/v27.0"
MAX_TENTATIVAS = 3
MAX_NA_PAGINA = 40
FORMATOS = {"feed": (1080, 1350), "story": (1080, 1920)}


def hoje():
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


# ---------- planilha ----------
def ler_preco(v):
    if v is None or str(v).strip() == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d,.]", "", str(v))
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    return float(s)


def ler_data(v):
    if v is None or str(v).strip() == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return datetime.strptime(str(v).strip(), "%d/%m/%Y").date()


def reais(v):
    return "R$ " + f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def ler_produtos():
    aba = load_workbook(RAIZ / "produtos.xlsx", data_only=True)["Produtos"]
    linhas = aba.iter_rows(values_only=True)
    colunas = [str(c or "").strip().lower() for c in next(linhas)]
    lojas = {n.lower(): n for n in CONFIG["lojas"]}
    produtos, vistos = [], set()
    for n, linha in enumerate(linhas, 2):
        if not any(linha):
            continue
        try:
            d = dict(zip(colunas, linha))
            t = lambda c: str(d.get(c) or "").strip()
            loja = lojas.get(t("loja").lower())
            if not loja:
                raise ValueError(f"loja desconhecida: {t('loja')!r}")
            if not t("nome"):
                raise ValueError("falta o nome")
            if not t("link").startswith("https://"):
                raise ValueError("o link precisa começar com https://")
            p = dict(loja=loja, nome=t("nome"), link=t("link"), foto=t("foto"), cupom=t("cupom"),
                     preco=ler_preco(d.get("preço")), antigo=ler_preco(d.get("preço antigo")),
                     validade=ler_data(d.get("válido até")))
        except ValueError as e:
            print(f"AVISO: linha {n} ignorada: {e}")
            continue
        p["exemplo"] = "example.com" in p["link"]
        p["id"] = hashlib.sha256(f"{p['link']}|{p['preco']}".encode()).hexdigest()[:12]
        if p["id"] not in vistos:
            vistos.add(p["id"])
            produtos.append(p)
    return produtos


def vencido(p):
    return bool(p["validade"] and p["validade"] < hoje())


# ---------- arte ----------
def fonte(peso, tamanho):
    if peso not in fonte.cache:
        fonte.cache[peso] = next(str(f.locate()) for f in arquivos_do_pacote("font-roboto")
                                 if f.name == f"Roboto-{peso}.ttf")
    return ImageFont.truetype(fonte.cache[peso], tamanho)


fonte.cache = {}


def quebrar(d, texto, f, largura):
    linhas = [""]
    for palavra in texto.split():
        teste = (linhas[-1] + " " + palavra).strip()
        if linhas[-1] and d.textlength(teste, font=f) > largura:
            linhas.append(palavra)
        else:
            linhas[-1] = teste
    return linhas


def caber(d, texto, peso, tamanho, largura, max_linhas=1):
    """Reduz a letra até o texto caber; em último caso corta com reticências."""
    for tam in range(tamanho, 29, -2):
        f = fonte(peso, tam)
        linhas = quebrar(d, texto, f, largura)
        if len(linhas) <= max_linhas and all(d.textlength(l, font=f) <= largura for l in linhas):
            return f, linhas
    linhas = linhas[:max_linhas]
    while d.textlength(linhas[-1] + "…", font=f) > largura:
        linhas[-1] = linhas[-1][:-1]
    linhas[-1] += "…"
    return f, linhas


def abrir_foto(p):
    foto = p["foto"]
    if not foto:
        if p["exemplo"]:
            return None
        raise ValueError("falta a foto")
    if foto.startswith("https://"):
        r = requests.get(foto, timeout=30)
        r.raise_for_status()
        origem = io.BytesIO(r.content)
    else:
        origem = RAIZ / "fotos" / Path(foto).name
        if not origem.exists():
            raise ValueError(f"foto não encontrada em fotos/: {foto}")
    img = ImageOps.exif_transpose(Image.open(origem)).convert("RGBA")
    base = Image.new("RGBA", img.size, "white")
    base.alpha_composite(img)
    return base.convert("RGB")


def criar_arte(p, formato, destino):
    L, A = FORMATOS[formato]
    cor, tinta = CONFIG["lojas"][p["loja"]]["fundo"], CONFIG["lojas"][p["loja"]]["texto"]
    img = Image.new("RGB", (L, A), cor)
    d = ImageDraw.Draw(img)
    m = 64
    # nos stories, o Instagram cobre o topo e o rodapé com os botões
    topo, fim = (250, A - 300) if formato == "story" else (56, A - 56)

    d.text((m, topo), p["loja"], font=fonte("Black", 62), fill=tinta)
    if p["preco"] and p["antigo"] and p["antigo"] > p["preco"]:
        pct = int((1 - p["preco"] / p["antigo"]) * 100)
        if pct:
            d.text((L - m, topo), f"-{pct}%", font=fonte("Black", 62), fill=tinta, anchor="ra")

    # o bloco de texto é medido primeiro; a foto ocupa o que sobrar
    f_nome, nome = caber(d, p["nome"], "Bold", 54, L - 2 * m, 2)
    alt_nome = f_nome.size * 1.18 * len(nome)
    texto_preco = reais(p["preco"]) if p["preco"] else "Veja o preço no link"
    f_preco, lp = caber(d, texto_preco, "Black", 150 if p["preco"] else 92, L - 2 * m)
    alt = alt_nome + 24 + f_preco.size + 84
    if p["antigo"] and p["preco"]:
        alt += 52
    if p["cupom"]:
        alt += 100
    y = fim - alt

    caixa = (m, topo + 104, L - m, int(y - 36))
    d.rounded_rectangle(caixa, 28, fill="white")
    foto = abrir_foto(p)
    lc, ac = caixa[2] - caixa[0], caixa[3] - caixa[1]
    if foto:
        foto = ImageOps.contain(foto, (lc - 56, ac - 56), Image.Resampling.LANCZOS)
        img.paste(foto, (caixa[0] + (lc - foto.width) // 2, caixa[1] + (ac - foto.height) // 2))
    else:
        d.text((L / 2, caixa[1] + ac / 2), "foto do produto", font=fonte("Bold", 48), fill="#8A8A8A", anchor="mm")

    for l in nome:
        d.text((m, y), l, font=f_nome, fill=tinta)
        y += f_nome.size * 1.18
    y += 24
    if p["antigo"] and p["preco"]:
        t, f = "de " + reais(p["antigo"]), fonte("Regular", 42)
        d.text((m, y), t, font=f, fill=tinta)
        d.line((m + d.textlength("de ", font=f), y + 27, m + d.textlength(t, font=f), y + 27), fill=tinta, width=4)
        y += 52
    d.text((m - 4, y + f_preco.size), lp[0], font=f_preco, fill=tinta, anchor="ls")
    y += f_preco.size + 44
    if p["cupom"]:
        f, c = caber(d, "CUPOM " + p["cupom"].upper(), "Bold", 44, L - 2 * m - 56)
        d.rounded_rectangle((m, y, m + d.textlength(c[0], font=f) + 56, y + 76), 14, fill=tinta)
        d.text((m + 28, y + 38), c[0], font=f, fill=cor, anchor="lm")
        y += 100
    d.text((m, fim), CONFIG["chamada_story"], font=fonte("Bold", 34), fill=tinta, anchor="ls")
    d.text((L - m, fim), "#publi", font=fonte("Bold", 34), fill=tinta, anchor="rs")
    destino.parent.mkdir(parents=True, exist_ok=True)
    img.save(destino, "JPEG", quality=92)


# ---------- legenda e página ----------
def criar_legenda(p):
    l = [f"🔥 {p['nome']}", ""]
    if p["preco"]:
        l.append(f"💰 De {reais(p['antigo'])} por {reais(p['preco'])}" if p["antigo"] else f"💰 {reais(p['preco'])}")
    if p["cupom"]:
        l.append(f"🎟️ Cupom: {p['cupom'].upper()}")
    if p["validade"]:
        l.append(f"⏰ Válido até {p['validade']:%d/%m/%Y}")
    l += [f"🛒 Loja: {p['loja']}", "👉 Link na bio", "",
          "Preço e estoque podem mudar a qualquer momento.", CONFIG["aviso"]]
    if p["loja"] == "Amazon":
        l.append(CONFIG["aviso_amazon"])
    return "\n".join(l + ["", CONFIG["hashtags"]])


def criar_pagina(itens, destino, pasta_artes="artes"):
    e = html.escape
    cards = "".join(
        f'<li><a href="{e(p["link"])}" rel="sponsored noopener" target="_blank">'
        f'<img src="{pasta_artes}/{p["id"]}-feed.jpg" alt="" width="1080" height="1350" loading="lazy">'
        f'<span><b>{e(p["nome"])}</b><small>{e(p["loja"])}</small>'
        f'<strong>{reais(p["preco"]) if p["preco"] else "Ver preço na loja"}</strong></span></a></li>'
        for p in itens)
    nome = e(CONFIG["nome_do_perfil"])
    destino.write_text(f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{nome}</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#fff;color:#1b1b1b;font:16px/1.4 system-ui,sans-serif}}
main{{max-width:640px;margin:auto;padding:28px 16px}}h1{{font-size:30px;line-height:1.1;margin:0 0 6px}}
p{{margin:0 0 20px;color:#555}}ul{{list-style:none;margin:0;padding:0}}li{{border-top:1px solid #ddd}}
a{{display:flex;gap:16px;align-items:center;padding:14px 0;color:inherit;text-decoration:none}}
a:focus-visible{{outline:3px solid #0b57d0}}img{{width:96px;height:auto;border-radius:8px;flex:none}}
span{{min-width:0;overflow-wrap:anywhere}}b,small,strong{{display:block}}small{{color:#555;margin:2px 0 6px}}strong{{font-size:20px}}
footer{{border-top:1px solid #ddd;padding-top:16px;font-size:14px;color:#555}}
</style></head><body><main><h1>{nome}</h1><p>Toque no produto para abrir a oferta na loja.</p>
<ul>{cards or "<li><p>Novas ofertas em breve.</p></li>"}</ul>
<footer>{e(CONFIG["aviso"])} {e(CONFIG["aviso_amazon"])} Preço e estoque podem mudar.</footer>
</main></body></html>""", encoding="utf-8")


# ---------- fila e publicação ----------
def ler_estado():
    return json.loads(ESTADO.read_text(encoding="utf-8"))


def salvar_estado(e):
    ESTADO.write_text(json.dumps(e, indent=2, ensure_ascii=False), encoding="utf-8")


def atualizar_pagina(produtos, estado, tambem=None):
    itens = [p for p in produtos if not vencido(p) and (p["id"] == tambem or estado.get(p["id"], {}).get("em"))]
    itens.sort(key=lambda p: "9" if p["id"] == tambem else estado[p["id"]]["em"], reverse=True)
    itens = itens[:MAX_NA_PAGINA]
    criar_pagina(itens, RAIZ / "docs" / "index.html")
    manter = {p["id"] for p in itens}
    for a in ARTES.glob("*.jpg"):
        if a.name.split("-")[0] not in manter:
            a.unlink()


def preparar():
    ATUAL.unlink(missing_ok=True)
    estado, produtos = ler_estado(), ler_produtos()
    for p in produtos:
        s = estado.get(p["id"], {})
        if p["exemplo"] or vencido(p) or s.get("tentativas", 0) >= MAX_TENTATIVAS or all(f in s for f in FORMATOS):
            continue
        try:
            for f in FORMATOS:
                criar_arte(p, f, ARTES / f"{p['id']}-{f}.jpg")
        except (OSError, ValueError, requests.RequestException) as e:
            print(f"AVISO: {p['nome']} pulado: {e}")
            continue
        atualizar_pagina(produtos, estado, p["id"])
        ATUAL.write_text(json.dumps({"id": p["id"], "legenda": criar_legenda(p)}, ensure_ascii=False), encoding="utf-8")
        print("Preparado:", p["nome"])
        return
    atualizar_pagina(produtos, estado)
    print("AVISO: a fila acabou. Adicione produtos em produtos.xlsx.")


def chamar(metodo, caminho, **params):
    r = requests.request(metodo, f"{API}/{caminho}", timeout=60, data=params if metodo == "POST" else None,
                         params=params if metodo == "GET" else None,
                         headers={"Authorization": "Bearer " + os.environ["IG_TOKEN"]})
    if not r.ok:
        raise RuntimeError(f"Instagram respondeu {r.status_code}: {r.text[:500]}")
    return r.json()


def situacao(container):
    return chamar("GET", container, fields="status_code").get("status_code")


def publicar_imagem(formato, url, legenda):
    conta = os.environ["IG_USER_ID"]
    extra = {"caption": legenda} if formato == "feed" else {"media_type": "STORIES"}
    container = chamar("POST", f"{conta}/media", image_url=url, **extra)["id"]
    for _ in range(30):
        s = situacao(container)
        if s == "FINISHED":
            break
        if s in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"o Instagram recusou a imagem ({s})")
        time.sleep(10)
    else:
        raise RuntimeError("o Instagram demorou demais para processar a imagem")
    try:
        return chamar("POST", f"{conta}/media_publish", creation_id=container)["id"]
    except (RuntimeError, requests.RequestException):
        # a resposta pode falhar mesmo com o post no ar: confere antes de tentar de novo
        time.sleep(15)
        if situacao(container) == "PUBLISHED":
            return container
        raise


def publicar():
    if not ATUAL.exists():
        print("Nada para publicar.")
        return
    atual, estado = json.loads(ATUAL.read_text(encoding="utf-8")), ler_estado()
    s = estado.setdefault(atual["id"], {})
    falhou = False
    for f in FORMATOS:
        if f in s:
            continue
        try:
            s[f] = publicar_imagem(f, f"{os.environ['BASE_URL']}/docs/artes/{atual['id']}-{f}.jpg", atual["legenda"])
            s["em"] = datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds")
            print("Publicado:", f)
        except (RuntimeError, requests.RequestException) as e:
            falhou = True
            print(f"ERRO no {f}: {e}")
        salvar_estado(estado)
    if falhou:
        s["tentativas"] = s.get("tentativas", 0) + 1
        salvar_estado(estado)
        sys.exit(1)


def simular():
    pasta = RAIZ / "simulacao"
    prontos = []
    for p in ler_produtos():
        if vencido(p):
            print("Vencido:", p["nome"])
            continue
        try:
            for f in FORMATOS:
                criar_arte(p, f, pasta / f"{p['id']}-{f}.jpg")
        except (OSError, ValueError, requests.RequestException) as e:
            print(f"AVISO: {p['nome']}: {e}")
            continue
        (pasta / f"{p['id']}-legenda.txt").write_text(criar_legenda(p), encoding="utf-8")
        prontos.append(p)
    pasta.mkdir(exist_ok=True)
    criar_pagina(prontos, pasta / "pagina-da-bio.html", ".")
    print(f"{len(prontos)} produto(s) simulados em {pasta}. Nada foi publicado.")


if __name__ == "__main__":
    comandos = {"simular": simular, "preparar": preparar, "publicar": publicar}
    if len(sys.argv) != 2 or sys.argv[1] not in comandos:
        sys.exit(__doc__)
    comandos[sys.argv[1]]()
