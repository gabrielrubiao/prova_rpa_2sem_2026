# Robo de Contas a Pagar — ContaFacil BPO

**Autor:** Gabriel  

**RA:** 6126070

Solucao modular de RPA em Python 3.10+ para automatizar o fluxo de Contas a Pagar da ContaFacil BPO (processamento de lotes, ERP legado desktop, raspagem de catalogo, extracao de faturas PDF com cotacoes assincronas, API REST do ERP, aprovacao no Portal de Fornecedores e envio de relatorio por e-mail).

---

## 1. Arquitetura da Solucao

```text
robo/main.py (CLI / Menu Interativo)
 ├── config/settings.py       --> .env / variaveis de ambiente tipadas
 ├── modules/logger.py        --> RotatingFileHandler (1 MB, 3 backups) + mascara LGPD
 ├── modules/state.py         --> Checkpoint incremental atomico (estado/estado.json)
 │
 ├── [1] modules/lote.py      --> dados/lotes/*.csv + fornecedores.xlsx --> saida/lote_resultado.csv
 ├── [2] modules/catalogo.py  --> /robots.txt + /catalogo/ (BS4)      --> saida/catalogo.csv
 ├── [3] modules/faturas.py   --> dados/faturas/*.pdf + asyncio API   --> saida/relatorio_faturas.xlsx
 ├── [4] modules/erp.py       --> Queue + Workers + Retry Backoff     --> saida/lancamentos_erp.csv
 ├── [5] modules/portal.py    --> Selenium (WebDriverWait, iframe, aba) --> saida/portal_*.csv
 ├── [6] modules/email_report.py --> smtplib + EmailMessage + anexo XLSX
 └── [7] modules/desktop.py   --> PyAutoGUI no ERP Tkinter            --> saida/evidencias/*.png
```

---

## 2. Instalacao

A partir da pasta `robo/`:

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

---

## 3. Configuracao (`.env`)

1. Copie `.env.example` para `.env`:
   ```bash
   cp .env.example .env
   ```
2. Preencha as variaveis com os valores do ambiente:
   - `SEU_RA`: seu RA academico (usado no `User-Agent` do catalogo e na observacao do portal).
   - `PORTAL_USUARIO` / `PORTAL_SENHA`: credenciais do Portal de Fornecedores.
   - `API_ERP_TOKEN`: token Bearer da API REST do ERP.
   - `LIMITE_ALCADA` (`10000.00`) e `LIMITE_MARKETING` (`5000.00`): limites de aprovacao automatica.
   - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USAR_TLS`, `SMTP_USUARIO`, `SMTP_SENHA`, `EMAIL_REMETENTE`, `EMAIL_DESTINATARIO`.
   - `SELENIUM_HEADLESS`: `true` para execucao em segundo plano ou `false` para visualizar o navegador.

Para conferir os tipos convertidos e garantir que segredos estao mascarados:

```bash
python main.py config
```

---

## 4. Como Executar

Em um terminal na raiz do repositorio, suba os sistemas-alvo:

```bash
python sistema/servidor.py --reset
```

Em outro terminal, dentro de `robo/`:

```bash
python main.py                 
python main.py config          
python main.py lote            
python main.py catalogo        
python main.py faturas         
python main.py erp             
python main.py portal         
python main.py email          
python main.py tudo           
python main.py tudo --limpar-estado 
```

Para a etapa desktop, abra o ERP legado em outro terminal e execute:

```bash
python sistema/erp_desktop.py

python main.py desktop
```

### Testes Automatizados (offline)

```bash
pytest -v tests
```

---

## 5. Decisoes e Limitacoes

### Decisoes Tecnicas
1. **Validacao de CNPJ restrita a caracteres de mascara padrao (`extrair_digitos_cnpj`) em `modules/lote.py`**
   - *Alternativa descartada:* remover todo caractere nao numerico com `re.sub(r"\D", "", texto)`.
   - *Motivo:* remover letras arbitrarias faria entradas corrompidas como `11.222.333/0001-8A` ou strings com lixo alfanumerico virarem falsos candidatos a digito; restringir a remocao apenas a `.`, `-` e `/` preserva a rejeicao fiel de dados sujos.
2. **Persistencia de estado separada por item e gravacao atomica (`os.replace`) em `modules/state.py` apenas para itens finalizados (`APROVADA` no portal e `LANCADO`/`JA_LANCADO` no ERP)**
   - *Alternativa descartada:* salvar `estado.json` apenas ao final da etapa ou gravar tambem itens `AGUARDANDO_HUMANO`.
   - *Motivo:* salvar a cada item concluido evita perda de progresso em `Ctrl+C` ou queda de rede; nao congelar `AGUARDANDO_HUMANO` no estado permite que uma reexecucao com `LIMITE_ALCADA` maior aprove faturas que antes excediam a alcada, sem reaprovar as ja `APROVADA`.
3. **`httpx.AsyncClient` com `asyncio.gather` para cotacoes em `modules/faturas.py`**
   - *Alternativa descartada:* envolver `requests.get` sincrono em `asyncio.to_thread` ou usar threads manuais.
   - *Motivo:* `httpx` oferece cliente assincrono nativo (`async with AsyncClient`) com pool de conexoes e timeout configuravel, executando `USD-BRL` e `EUR-BRL` concorrentemente em ~1s sem sobrecarga de threads adicionais.
4. **Preenchimento via area de transferencia (`pyperclip` + `Ctrl+V`) com verificacao da janela de erro do ERP em `modules/desktop.py`**
   - *Alternativa descartada:* usar `pyautogui.write()` caractere a caractere e assumir sucesso sem checar dialogos.
   - *Motivo:* no Windows com layout PT-BR, `pyautogui.write()` pode perder maiusculas (`pg` em vez de `PG`, rejeitado pela regex `PG-\d{4}` do ERP) ou mapear incorretamente caracteres especiais; usar `Ctrl+V` apos `Ctrl+A` e validar ausencia da janela `"ERP Legado - Erro"` antes de gravar o `estado.json` garante fidelidade e integridade.

### Limitacoes Conhecidas e Melhorias Futuras
1. **Dependencia de geometria relativa para garantir foco no campo inicial do ERP desktop (`modules/desktop.py`)**
   - *Limitacao:* o clique preventivo no campo `ID do pagamento` assume a janela padrao `480x300` definida em `sistema/erp_desktop.py`; se a resolucao/escala DPI do Windows variar drasticamente ou a janela sofrer redimensionamento futuro, o clique pode errar o campo.
   - *Como corrigir:* utilizar localizacao por imagem de ancora (`pyautogui.locateOnScreen` com imagem do rotulo `"ID do pagamento:"`) ou acessibilidade UI Automation (`pywinauto`) para focar o controle exato pelo indice/nome.
2. **Reconciliacao unidirecional do `estado.json` em relacao ao servidor (`modules/erp.py` e `modules/portal.py`)**
   - *Limitacao:* se `sistema/servidor.py --reset` for executado manualmente sem passar `--limpar-estado` ao robo, o `estado.json` continuara considerando as faturas ja lancadas/aprovadas e nao as reenviara.
   - *Como corrigir:* adicionar na inicializacao do comando `erp`/`portal` uma verificacao opcional contra endpoints de consulta (`GET`) ou armazenar um identificador de sessao/execucao do servidor no `estado.json` para invalidacao automatica apos reset.
3. **Extracao de texto de PDFs exclusivamente vetoriais (`modules/faturas.py`)**
   - *Limitacao:* `pypdf` extrai apenas texto embutido no PDF; caso um fornecedor envie uma fatura realmente digitalizada como imagem (sem camada de texto), ela sera classificada como `ARQUIVO_ILEGIVEL`.
   - *Como corrigir:* integrar um estagio de fallback com OCR (`pytesseract` + `pdf2image` ou `pypdfium2`) quando `extract_text()` retornar string vazia em arquivos PDF validos.
