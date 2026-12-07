# Conferência de Lojas

Aplicativo Windows que transforma as planilhas de pedido por loja (`Pedido_MARCA....xlsx`)
na planilha de importação `PLANILHA DE PEDIDOS`, conferindo as lojas contra a lista
oficial (`lojas.txt`) e preenchendo preço, cliente, mensagem da nota e demais campos.

Para usar sem instalar nada além do programa, baixe e rode
[`instalador/Instalar_ConferenciaLojas_1.2.exe`](instalador/Instalar_ConferenciaLojas_1.2.exe).

## Tecnologias e dependências

| O quê | Para quê | Onde é usado |
|---|---|---|
| [Python](https://www.python.org/) 3.11+ (testado no 3.13) | Linguagem do projeto | todo o código |
| [openpyxl](https://openpyxl.readthedocs.io/) ≥ 3.1 | Ler as planilhas `.xlsx` (pedidos e preços) | `conferencia.py` |
| tkinter (vem com o Python) | Interface gráfica: menu lateral, telas, animações | `interface.py` |
| Biblioteca padrão: `zipfile`, `xml.etree`, `re`, `threading`, `json` | Escrever a planilha de saída editando o XML do modelo, rodar a geração em segundo plano, salvar configurações | `conferencia.py`, `interface.py` |
| [PyInstaller](https://pyinstaller.org/) ≥ 6.0 | Empacotar tudo num único `ConferenciaLojas.exe` | `build.bat` |
| [Inno Setup](https://jrsoftware.org/isinfo.php) 6 | Gerar o instalador `.exe` (assistente em português, atalhos, desinstalador) | `instalador.iss`, `build.bat` |
| [Pillow](https://python-pillow.org/) | Converter a imagem da pena no ícone `icone.ico` (só ao trocar o ícone) | `gerar_icone.py` |

As dependências Python estão em [`requirements.txt`](requirements.txt). O programa
empacotado (`.exe` ou instalador) não precisa de Python nem de nenhuma dessas
bibliotecas no PC de quem usa.

A planilha de saída é escrita direto no XML do `.xlsx` (e não pelo openpyxl) porque o
modelo tem listas suspensas que o openpyxl apagaria ao salvar. Assim a saída fica
idêntica ao modelo, só com a aba **PEDIDO** preenchida.

## Estrutura do projeto

| Arquivo | Conteúdo |
|---|---|
| `conferencia.py` | Regras de negócio: leitura do `lojas.txt`, das planilhas de pedido e de preços, conferência das lojas, geração da planilha (Início e lote). Ponto de entrada do `.exe`. |
| `interface.py` | Interface gráfica (telas Início, Gerar em lote e Configurações). |
| `test_conferencia.py` | Testes automatizados (`unittest`). |
| `lojas.txt` | Lista oficial de lojas, uma por linha. |
| `PLANILHA DE PEDIDOS.xlsx` | Modelo da planilha de saída. |
| `icone.ico`, `icone.png`, `pena_original.png`, `gerar_icone.py` | Ícone do programa e o script que o gera. |
| `build.bat` | Gera o `.exe` e o instalador. |
| `instalador.iss` | Script do Inno Setup. |
| `instalador/` | Instalador pronto para distribuir. |

## Como funciona

Lê uma planilha `.xlsx` com as lojas na linha 1 (cabeçalho) e, abaixo de cada loja, os
valores `0`, `1` a `10`, `ME`, `1ME` a `10ME` ou `X` por produto. Pega só os números de `1` a `10`
(tester) e `ME`/`1ME` a `10ME` (o resto é ignorado) e
gera `PLANILHA DE PEDIDOS - novo.xlsx` na mesma pasta da planilha escolhida.

O arquivo gerado é uma cópia idêntica do modelo `PLANILHA DE PEDIDOS.xlsx` (abas,
formatação, filtros e listas suspensas), com a aba **PEDIDO** preenchida a partir da
linha 2, uma linha por loja × produto:

| Coluna | Campo | Valor |
|---|---|---|
| A | TIPO PEDIDO | `TRANSFERENCIA TESTER 18` se for `1` a `10`; `TRANSFERENCIA ME` se for `ME` a `10ME`; seguido de espaço e da primeira letra da marca (ex.: `TRANSFERENCIA TESTER 18 N`, `TRANSFERENCIA ME S`) |
| B | PRODUTO | `COD_PP` se for `1` a `10`; `COD_ME` se for `ME` a `10ME` |
| C | QTD.VEN | o valor da célula: `1` a `10` (número) ou `ME`, `1ME` a `10ME` (ex.: `4`, `4ME`) |
| D | PRC.VEN | `VALOR UNITARIO` da planilha de preços para o código da coluna B, em R$ (vazio se não houver preço ou planilha) |
| G | CLIENTE | `FIL018` |
| N | PED.CLIENTE | código da loja (`NN-NNN`), com sufixo a cada 99 repetições da MSG NOTA (veja abaixo) |
| Q | MSG NOTA | `NN-NNN TESTER SEPHORA MARCA` se for `1` a `10`; `NN-NNN TRANSFORMAR TESTER SEPHORA MARCA` se for `ME` a `10ME` |
| X | DESCONTO | `NÃO` |

A marca vem do nome da planilha, que deve seguir o padrão `Pedido_NOME DA MARCA_....xlsx`
(ex.: `Pedido_NARS_2026-09-04..2026-10-03.xlsx` → `NARS`). Ela é usada exatamente como
está escrita no nome. Fora desse padrão, o programa avisa e não gera o arquivo.

**Limite de 99 por MSG NOTA:** dentro de cada arquivo gerado, as linhas com a mesma
MSG NOTA (código + `TESTER SEPHORA`/`TRANSFORMAR TESTER SEPHORA` + marca) são contadas.
Da 1ª à 99ª, o PED.CLIENTE fica só com o código (`20-050`). Da 100ª à 198ª, ganha `1`
(`20-0501`). Da 199ª à 297ª, ganha `2` (`20-0502`), e assim por diante. A MSG NOTA não
muda. Cada MSG NOTA tem a sua contagem: TESTER e TRANSFORMAR TESTER da mesma loja, ou
marcas diferentes, contam separado.

As outras colunas ficam em branco. Ordem: por loja, na ordem do `lojas.txt`, primeiro os `1`, depois os
`ME`. Se o arquivo de saída já existir, ele é substituído. A planilha escolhida e o
modelo não são alterados.

## Como usar

1. Deixe na mesma pasta do `ConferenciaLojas.exe`:
   - `lojas.txt`: uma loja por linha, só o código ou código e nome:
     ```
     20-256
     20-257 LOJA MOOCA (SP)
     ```
   - `PLANILHA DE PEDIDOS.xlsx`: o modelo, com a aba `PEDIDO`.
2. Abra o `ConferenciaLojas.exe`.
3. Na tela **Início**, clique em **Anexar planilha .xlsx** e escolha a planilha.
   Uma animação acompanha a geração.
4. Ao terminar, a tela mostra o resumo da conferência (lojas encontradas, duplicadas,
   faltando, não reconhecidas, totais de 1 e ME) e os botões **Abrir planilha** e
   **Abrir pasta**.

### Gerar em lote

Na tela **Gerar em lote** (menu lateral) dá para anexar várias planilhas de uma vez
(**Adicionar planilhas**, com seleção múltipla) e clicar em **Gerar em lote**.

- Os pedidos de todas as planilhas são juntados e divididos em arquivos de **N lojas**
  (padrão 7, ajustável em Configurações), na ordem em que as lojas estão no `lojas.txt`
  (ex.: com 7, o arquivo 1 tem as 7 primeiras lojas da lista que têm pedido).
- Cada arquivo leva os pedidos dessas lojas vindos de **todas** as planilhas anexadas.
  Dentro do arquivo: por loja, depois na ordem em que as planilhas foram anexadas,
  primeiro os `1` e depois os `ME`. A MSG NOTA usa a marca da planilha de origem.
- Nomes: `PLANILHA DE PEDIDOS - (1).xlsx`, `PLANILHA DE PEDIDOS - (2).xlsx`...
  Arquivos com o mesmo nome são substituídos.
- Só entram lojas que têm pelo menos um `1` ou `ME`.
- Se uma planilha tiver problema (nome fora do padrão, arquivo corrompido), nada é
  gerado e a mensagem diz qual planilha é.

### Configurações

Na tela **Configurações** (menu lateral):

- **Pasta de destino**: onde as planilhas geradas (Início e Gerar em lote) serão
  salvas. Sem escolha, vão para a mesma pasta da planilha anexada (no lote, a da
  primeira planilha da lista).
- **Lojas por arquivo**: quantas lojas ficam juntas em cada arquivo do Gerar em lote
  (botões `−` e `+`, de 1 a 99; padrão 7).
- **Anexar planilha de preços**: a planilha com `CODIGO` (coluna A) e `VALOR UNITARIO`
  (coluna K). O programa guarda uma cópia; para atualizar os preços, anexe a planilha
  nova de novo. **Remover** apaga só essa cópia. Sem planilha de preços, o PRC.VEN fica
  em branco. Produtos sem preço aparecem no resultado da geração.

Tudo fica salvo em `%APPDATA%\ConferenciaLojas\` (`config.json` e `precos.xlsx`).

Regras:
- O código (`20-256`) é o identificador. Ele pode estar em qualquer posição do texto da
  célula (`20-256`, `Loja 20-256 Mooca`...).
- Ordem: as lojas saem na mesma ordem em que estão no `lojas.txt` (na planilha gerada, no
  lote e no resumo). Na versão web, o botão **Ordenar do menor para o maior** (Configurações >
  Lista de lojas) reorganiza e salva a lista em ordem numérica de código (`20-256` antes de
  `20-1000`).
- As colunas `COD_PP` e `COD_ME` da planilha são localizadas pelo nome do cabeçalho.
- Só uma aba da planilha é lida: a primeira, da esquerda para a direita, que tem código de loja
  na linha 1 (ex.: `Com alteração` antes de `TESTER`). As outras abas com lojas não entram no
  pedido nem na conferência; elas aparecem no resultado como **abas ignoradas**.
- Linhas sem `PRODUTO`, `COD_PP` e `COD_ME` (ex.: totais no fim da aba) são ignoradas.
- Pedido de tester sem `COD_PP` ou de ME sem `COD_ME` não vira linha na planilha; o produto
  aparece no resultado como **Sem código**.
- Colunas com código no padrão `NN-NNN` que não está no `lojas.txt` não entram no
  pedido; elas só aparecem como **não reconhecidas** no resumo.

## Instalador

`instalador\Instalar_ConferenciaLojas_<versão>.exe` é o arquivo para distribuir. Quem
recebe só precisa rodá-lo (não precisa de Python nem de administrador). Ele:

- instala em `%LOCALAPPDATA%\Programs\ConferenciaLojas` o `ConferenciaLojas.exe`,
  o `lojas.txt`, a `PLANILHA DE PEDIDOS.xlsx` e este README;
- cria o atalho no menu Iniciar e, se marcado, na área de trabalho;
- registra o desinstalador em Configurações > Aplicativos.

Reinstalar uma versão nova substitui o `lojas.txt` e o modelo pelos que vêm no
instalador. As configurações e a planilha de preços anexada ficam em
`%APPDATA%\ConferenciaLojas` e são mantidas.

## Como gerar o .exe e o instalador

Requer Python 3.11+ e [Inno Setup 6](https://jrsoftware.org/isinfo.php) no Windows
(`winget install --id JRSoftware.InnoSetup -e`). Dê dois cliques em `build.bat` ou rode:

```bat
build.bat
```

Saídas: `dist\ConferenciaLojas.exe` (com `lojas.txt` e o modelo ao lado) e o instalador
em `instalador\`. A versão fica em `instalador.iss` (`AppVersao`).

O ícone (`icone.ico`) é gerado a partir da imagem da pena com:

```bat
python gerar_icone.py pena_original.png
```

## Rodar sem gerar o .exe

```bat
python -m pip install -r requirements.txt
python conferencia.py
```

## Testes

```bat
python -m unittest test_conferencia -v
```

## Versão web

Além do aplicativo Windows, o repositório tem um site (Django, pasta `web/`) que faz a
mesma conferência e geração pelo navegador, com login. Ele usa o mesmo `conferencia.py`,
o `lojas.txt` e o modelo `PLANILHA DE PEDIDOS.xlsx` da raiz, então as regras e a planilha
gerada são as mesmas do `.exe`. Fica no branch `web`.

| O quê | Para quê | Onde é usado |
|---|---|---|
| [Django](https://www.djangoproject.com/) 5.2 | Site, login, administração de usuários | `web/` |
| [PostgreSQL](https://www.postgresql.org/) (`psycopg`) | Banco em produção; localmente usa SQLite | `DATABASE_URL` |
| [dj-database-url](https://github.com/jazzband/dj-database-url) | Ler `DATABASE_URL` | `web/site_conferencia/settings.py` |
| [gunicorn](https://gunicorn.org/) | Servidor de produção | `render.yaml` |
| [WhiteNoise](https://whitenoise.readthedocs.io/) | Servir os arquivos estáticos | `web/site_conferencia/settings.py` |

As dependências estão em [`requirements-web.txt`](requirements-web.txt).

### Rodar localmente

```bat
python -m pip install -r requirements-web.txt
python web/manage.py migrate
python web/manage.py createsuperuser
python web/manage.py runserver
```

Abra http://127.0.0.1:8000. Localmente o `manage.py` liga o modo de desenvolvimento
(`DEBUG=1`) e usa um banco SQLite (`web/db.sqlite3`). Testes:

```bat
python web/manage.py test pedidos
```

### Variáveis de ambiente

| Variável | Para quê |
|---|---|
| `SECRET_KEY` | Obrigatória em produção (o Render gera sozinho). |
| `DEBUG` | `False` por padrão; `manage.py` define `1` só para uso local. |
| `ALLOWED_HOSTS` | Domínios aceitos, separados por vírgula (`.onrender.com`). |
| `DATABASE_URL` | Banco PostgreSQL (string de conexão do Supabase, colada no painel do Render). Obrigatória quando `DEBUG` é falso: sem ela o site não sobe, em vez de cair em SQLite. |

### Publicar no Render

O arquivo [`render.yaml`](render.yaml) é um Blueprint com o serviço web `conferencia-lojas`
(plano `free`, branch `web`). O banco PostgreSQL fica no [Supabase](https://supabase.com/),
não no Render.

No plano gratuito do Render o serviço dorme após 15 minutos sem acesso (o primeiro acesso
depois disso demora cerca de 1 minuto), tem CPU reduzida (gerações grandes ficam mais lentas)
e não tem Shell; por isso o administrador é criado a partir do seu computador (passo 3 abaixo).

**Banco no Supabase**

1. Crie um projeto no Supabase e guarde a senha do banco.
2. Clique em **Connect** e copie a string do **Session pooler** (porta `5432`, host
   `*.pooler.supabase.com`). Não use *Direct connection* (só IPv6, o Render não alcança) nem o
   *Transaction pooler* (porta `6543`). Troque `[YOUR-PASSWORD]` pela senha.
3. No Render, cole essa string na variável `DATABASE_URL` (o Blueprint a declara com
   `sync: false`, então o Render pede o valor na criação). Ela também precisa existir durante o
   build, porque o `collectstatic` carrega as configurações; as variáveis do Render valem nos dois.
4. **Segurança:** desative a Data API em **Project Settings > Data API** (ou tire `public` dos
   schemas expostos). As tabelas que o Django cria em `public` não têm RLS; com a API ligada, a
   planilha de preços e os hashes de senha ficariam legíveis pela API REST do Supabase com a
   chave anon.
5. No plano gratuito, o projeto é pausado após cerca de 7 dias sem atividade; é preciso
   reativá-lo no painel.

1. No Render, **New > Blueprint**, escolha este repositório e o branch `web`.
2. Confirme a criação. O build roda `web/build.sh` (instala as dependências e roda o
   `collectstatic`) e, a cada início, o serviço aplica as migrações.
3. Quando o deploy terminar, crie o primeiro administrador **no seu computador**, apontando
   para o banco do Supabase (PowerShell, na pasta do repositório, branch `web`):
   ```powershell
   python -m pip install -r requirements-web.txt
   $env:DATABASE_URL = "<string do Session pooler>?sslmode=require"
   python web/manage.py createsuperuser
   Remove-Item Env:DATABASE_URL
   ```
4. Entre no site, abra `/admin` e cadastre os usuários que vão usar o sistema.
5. Em **Configurações**, anexe a planilha de preços (`CODIGO` na coluna A e
   `VALOR UNITARIO` na coluna K).

O serviço roda `gunicorn` com 1 worker e timeout de 120 segundos (`--workers 1 --timeout 120`),
porque gerar um lote grande pode levar mais que os 30 segundos padrão. Com um worker, uma
geração roda por vez (as outras esperam) e o pico de memória fica em cerca de 343 MB para um
lote de 30 planilhas de 3.000 linhas, dentro dos 512 MB da instância. Lotes maiores exigem um
plano maior do Render. O Render confere
`/saude` (resposta `ok`, sem login, sem checar o Host e sem redirecionar para HTTPS) para saber se o serviço
está de pé. Os logs vão para o stderr (aparecem em **Logs** no Render): erros 500 saem com o
traceback, sem o conteúdo das requisições.

**Limites de envio:** 10 MB por planilha, 30 planilhas por lote e **100 MB no total do lote**
(qualquer outro envio, 12 MB). Acima disso o site responde 413 antes de ler o arquivo, e a
tela do lote avisa antes de enviar. A instância tem 512 MB de memória; o limite em bytes não
limita o número de linhas, e planilhas com centenas de milhares de linhas gastam muita
memória (medido: 10 planilhas de 90 mil linhas, 31 MB no total, chegaram a 3 GB).

O site só responde em HTTPS (redirecionamento, cookies seguros e HSTS de 1 ano).
`python web/manage.py check --deploy` precisa de `DEBUG=False` e `SECRET_KEY` (e `DATABASE_URL`) definidos
no ambiente; sem eles o Django confere a configuração de desenvolvimento. Ele mostra apenas dois avisos, deixados de propósito:
`SECURE_HSTS_INCLUDE_SUBDOMAINS` e `SECURE_HSTS_PRELOAD`. O domínio `onrender.com` não
é nosso, então não faz sentido forçar HSTS nos subdomínios nem entrar na lista de
pré-carregamento dos navegadores. Com um domínio próprio, dá para ligar os dois.

## Licença

MIT. Veja [LICENSE](LICENSE).
