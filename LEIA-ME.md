# Promoções automáticas no Instagram

Cada execução pega o próximo produto da planilha e publica **1 post + 1 story**.
São 5 execuções por dia, por volta de 9h07, 12h07, 15h07, 18h07 e 21h07 (Brasília).
Ou seja: 5 produtos novos por dia. Nada se repete; quando a fila acaba, as publicações param.

## No dia a dia

1. Preencha `produtos.xlsx` e apague as linhas de EXEMPLO.
   - **Obrigatórios:** Loja, Nome, Link (de afiliado, com `https://`) e Foto.
   - **Foto:** o nome do arquivo que está na pasta `fotos` (ex.: `fone.jpg`) ou um link direto da imagem.
   - **Opcionais:** Preço antigo, Preço, Cupom e Válido até (dia/mês/ano). Produto vencido não é publicado.
2. Envie a planilha e as fotos para o repositório no GitHub (**Add file > Upload files**).

Para ver as artes antes, sem publicar:

```powershell
.\.venv\Scripts\python.exe promo.py simular
```

O resultado fica na pasta `simulacao`. Nome do perfil, cores, hashtags e avisos ficam em `config.json`.

## Configuração (uma vez só)

**1. GitHub**
1. Crie uma conta em github.com e um repositório **público** (o Instagram precisa conseguir abrir as imagens).
   A planilha também fica pública: não coloque nela nada particular.
2. Envie os arquivos desta pasta, inclusive `.github`. Não envie `.venv` nem `simulacao`.

**2. Meta**
1. Em developers.facebook.com, crie um app do tipo Empresa (Business) e adicione o produto Instagram.
2. Abra **Instagram > API setup with Instagram business login**.
3. Em **Generate token**, conecte o seu Instagram e copie o token e o ID da conta.
   Para uso só na sua conta, a Meta não exige análise do app.

**3. Chaves no GitHub** (Settings > Secrets and variables > Actions)
- Em **Secrets**, crie `IG_TOKEN` (o token) e `IG_USER_ID` (o ID da conta).
- Nunca coloque o token na planilha, nos arquivos ou em conversas.

**4. Página da bio** (Settings > Pages)
- Escolha **Deploy from a branch**, a branch principal e a pasta `/docs`.
- Coloque o endereço gerado na bio do Instagram.

**5. Ligar**
- Em **Variables** (ao lado de Secrets), crie `PUBLICAR` com o valor `sim`. **A partir daí ele publica de verdade.**
- Para testar na hora: **Actions > Publicar promoções > Run workflow**.
- Para pausar, mude `PUBLICAR` para `nao`.

## Manutenção

- **O token vence em 60 dias.** Gere outro a cada 50 dias, mais ou menos, e troque o `IG_TOKEN`.
- Se uma publicação falhar, a execução aparece em vermelho na aba Actions. O produto é tentado até 3 vezes.
- Se um produto não sair, abra a execução e procure por `AVISO`: costuma ser foto ou link faltando.
