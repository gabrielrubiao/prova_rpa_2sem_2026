# Process Definition Document (PDD) — Contas a Pagar (ContaFacil BPO)

## 1. Visao Geral do Processo
Este documento define o processo de **Contas a Pagar** da **ContaFacil BPO**, abrangendo validacao de lotes de pagamento, lancamento em ERP legado desktop, coleta de catalogo de referencia, extracao de faturas em PDF com conversao cambial, integracao REST com ERP, aprovacao no Portal de Fornecedores e envio de relatorio gerencial por e-mail.

---

## 2. Matriz de Viabilidade (Automacao RPA)

| Etapa | Regras Claras | Dados Estruturados | Volume / Repeticao | Estabilidade do Sistema | Decisao | Justificativa |
|---|---|---|---|---|---|---|
| 1. Validacao de Lotes (`lote`) | Alta (regras deterministas e ordem fixa) | Media-Alta (CSV `;` com formatacao suja normalizavel) | Alto (multiplos lotes e linhas) | Alta (arquivos locais) | **Automatizar** | Regras puras (CNPJ, alcada, Marketing) eliminam erro manual e padronizam saida. |
| 2. Lancamento ERP Legado (`desktop`) | Alta (4 campos + TAB + ENTER) | Alta (leitura de `lote_resultado.csv` ja normalizado) | Medio-Alto | Media (GUI Tkinter fixa, sem API) | **Automatizar (PyAutoGUI)** | Unico meio sem alterar o sistema legado; exige janela ativa, `FAILSAFE` e evidencias visuais. |
| 3. Coleta de Catalogo (`catalogo`) | Alta (seletores CSS fixos, preco promo vs regular) | Alta (HTML semantico paginado) | Medio | Alta (HTTP estatico + `robots.txt`) | **Automatizar** | Extracao rapida e auditavel respeitando `robots.txt` e `Crawl-delay`. |
| 4. Leitura de Faturas PDF (`faturas`) | Alta (3 leiautes mapeados + cambio) | Media (PDF texto, 3 formatos + excecoes) | Medio-Alto | Alta (API de cotacao com latencia fixa) | **Automatizar** | Regex + `asyncio` reduzem tempo de consolidacao; excecoes sao desviadas para `pendencias` e `anomalias`. |
| 5. Lancamento API ERP (`erp`) | Alta (contrato JSON + HTTP status) | Alta (aba `faturas` do Excel) | Medio-Alto | Media (503 intermitente proposital) | **Automatizar** | Fila com *workers* + retry exponencial + `estado.json` garante throughput e idempotencia. |
| 6. Aprovacao no Portal (`portal`) | Alta (mapeamento categoria->CC e alcada) | Alta (tabela JS paginada) | Medio | Media (carregamento JS assincrono, `iframe`, `confirm`, nova aba) | **Automatizar parcialmente** | Faturas ate `LIMITE_ALCADA` sao aprovadas pelo robo; acima da alcada ficam como `AGUARDANDO_HUMANO`. |
| 7. Resumo por E-mail (`email`) | Alta (template + totais + anexo) | Alta (CSVs e XLSX gerados) | Diario/por lote | Alta (SMTP) | **Automatizar** | Padroniza prestacao de contas ao gestor com anexo consolidado. |

---

## 3. Fluxo AS-IS vs TO-BE

### AS-IS (Processo Manual Atual)
1. Analista abre planilhas CSV de lotes, corrige formatos manualmente, valida CNPJs em sites externos e verifica fornecedores de Marketing no `fornecedores.xlsx`.
2. Analista digita linha por linha os pagamentos aprovados na janela do ERP Legado Desktop.
3. Analista navega manualmente pelas paginas do catalogo para conferir precos de referencia.
4. Analista abre cada PDF de fatura, copia numero, documento, datas e valor para o Excel, consulta cotacoes USD/EUR no navegador e calcula o total em BRL.
5. Analista registra cada fatura no ERP via sistema/requisicoes e acompanha falhas manualmente.
6. Analista acessa o Portal de Fornecedores, percorre todas as paginas, aprova uma a uma escolhendo centro de custo, digitando observacao, confirmando e anotando protocolos.
7. Analista redige e-mail ao gestor com o resumo e anexa a planilha.

### TO-BE (Processo Automatizado pelo Robo)
1. **Lotes (`lote`)**: le CSVs, normaliza dados, aplica regras na ordem e gera `lote_resultado.csv`.
2. **Catalogo (`catalogo`)**: valida `robots.txt`, coleta todas as paginas respeitando `Crawl-delay` e gera `catalogo.csv`.
3. **Faturas (`faturas`)**: extrai dados via Regex dos 3 leiautes, busca cotacoes USD/EUR em paralelo (`asyncio`), classifica `pendencias` e `anomalias` e gera `relatorio_faturas.xlsx`.
4. **ERP API (`erp`)**: enfileira faturas validas em `queue.Queue`, envia em paralelo com threads *workers*, aplica backoff exponencial em `503` e salva checkpoint em `estado.json` gerando `lancamentos_erp.csv`.
5. **Portal (`portal`)**: autentica via Selenium com `WebDriverWait`, extrai todas as paginas (`portal_pendencias.csv`), aprova itens dentro da alcada (`Select`, `iframe`, `confirm`, nova aba), marca excedentes como `AGUARDANDO_HUMANO` e salva `portal_aprovacoes.csv`.
6. **E-mail (`email`)**: consolida indicadores de todas as saidas e envia e-mail com `relatorio_faturas.xlsx` anexado.
7. **ERP Desktop (`desktop`)**: executado com a janela do ERP aberta, digita apenas registros `APROVADO` de `lote_resultado.csv` via PyAutoGUI e salva capturas antes e depois.

---

## 4. Regras de Negocio e Excecoes

### Decisoes Autonomas vs Desvios Humanos
- **Lotes**:
  - `ERRO_CRITICO` (valor vazio, nao numerico ou `<= 0`): interrompe apenas o lote corrente (`break`); linhas seguintes do mesmo lote viram `NAO_PROCESSADO` para revisao operacional.
  - `REJEITADO_CADASTRO`: CNPJ invalido (digitos verificadores incorretos ou tamanho diferente de 14).
  - `AUDITORIA`: valor `> LIMITE_ALCADA` ou fornecedor `Marketing` com valor `> LIMITE_MARKETING`. Devolvido para analise humana.
  - `APROVADO`: elegivel para lancamento no ERP desktop.
- **Faturas PDF**:
  - `pendencias`: `ARQUIVO_ILEGIVEL` (PDF corrompido/vazio), `CAMPO_AUSENTE:<campo>` ou `FORNECEDOR_NAO_CADASTRADO`. Exigem acao humana junto ao fornecedor/cadastro.
  - `anomalias`: faturas lidas que permanecem no relatorio, porem sinalizadas ao humano (`NUMERO_DUPLICADO`, `VENCIMENTO_ANTES_EMISSAO`, `VALOR_ACIMA_ALCADA`).
- **Portal de Fornecedores**:
  - `valor <= LIMITE_ALCADA`: aprovado automaticamente no centro de custo correspondente (`CC-100` a `CC-500`) com registro de protocolo.
  - `valor > LIMITE_ALCADA`: nao aprovado; recebe `AGUARDANDO_HUMANO`.

---

## 5. Sistemas, Credenciais e Entradas/Saidas

| Etapa | Sistema / Origem | Credencial / Autenticacao | Entradas | Saidas |
|---|---|---|---|---|
| `lote` | Sistema de arquivos local | Nenhuma | `dados/lotes/*.csv`, `dados/fornecedores.xlsx` | `robo/saida/lote_resultado.csv` |
| `desktop` | ERP Legado Desktop (Tkinter) | Nenhuma (janela local) | `robo/saida/lote_resultado.csv` | Registros no ERP + `robo/saida/evidencias/*.png` |
| `catalogo` | `GET /robots.txt`, `/catalogo/` | `User-Agent` identificavel | HTML paginado | `robo/saida/catalogo.csv` |
| `faturas` | `dados/faturas/*.pdf`, `GET /api/cotacao/<MOEDA>-BRL` | Nenhuma | PDFs + `fornecedores.xlsx` + JSON cotacoes | `robo/saida/relatorio_faturas.xlsx` |
| `erp` | `POST /api/erp/lancamentos` | `Authorization: Bearer <API_ERP_TOKEN>` | Aba `faturas` do Excel + `estado.json` | `robo/saida/lancamentos_erp.csv` |
| `portal` | Portal Web (`/portal/login.html`) | `PORTAL_USUARIO` e `PORTAL_SENHA` (`.env`) | Paginas web + `estado.json` | `portal_pendencias.csv`, `portal_aprovacoes.csv` |
| `email` | Servidor SMTP (`SMTP_HOST:SMTP_PORT`) | `SMTP_USUARIO` / `SMTP_SENHA` (TLS opcional) | Arquivos de `robo/saida/` | E-mail com `relatorio_faturas.xlsx` |

---

## 6. Controles, Riscos e Segregacao de Funcoes

1. **Limite de Alcada e Governanca**:
   - `LIMITE_ALCADA` (padrao `10000.00`) e `LIMITE_MARKETING` (padrao `5000.00`) sao definidos pela Controladoria/Diretoria Financeira e configurados via variaveis de ambiente (`.env`), nunca *hardcoded* no codigo.
2. **Segregacao de Funcoes (SoD — *Segregation of Duties*)**:
   - **Risco identificado**: neste fluxo, a mesma automacao (`robo`) prepara/lanca faturas na API do ERP (`erp`) e aprova faturas no Portal (`portal`). Em ambiente produtivo real, concentrar criacao/lancamento e aprovacao financeira na mesma conta de servico viola o principio de segregacao de funcoes e facilita fraude ou erro sistemico sem dupla checagem.
   - **Recomendacao**: utilizar contas de servico distintas com permissoes minimas (uma conta apenas para captura/lancamento e outra exclusiva para pre-aprovacao dentro de alcada reduzida), exigir aprovacao humana obrigatoria acima da alcada (`AGUARDANDO_HUMANO` / `AUDITORIA`), manter trilha de auditoria imutavel (`protocolo`, `RA`, timestamp) e revisao diaria das anomalias.
3. **Duplicidade e Interrupcao no Meio da Execucao**:
   - O progresso e persistido a cada item concluido em `robo/estado/estado.json` via escrita atomica (`os.replace`).
   - Em caso de queda de energia, `Ctrl+C` ou falha de rede, a reexecucao pula itens ja concluidos no `erp` (`JA_LANCADO`, `tentativas = 0`, sem `POST`) e no `portal` (mantendo `centro_custo` e `protocolo`), retomando do ponto de parada.
   - Para uma execucao limpa do zero, utiliza-se `python main.py tudo --limpar-estado`.
4. **Divergencia entre Estado Local (`estado.json`) e Sistema-Alvo**:
   - **Cenario 1 (estado diz "lancado/aprovado", mas sistema foi resetado ou nao possui o registro)**: o robo confiara no `estado.json` e nao reenviara o `POST` (ou nao reaprovara no portal), causando falso positivo local (`JA_LANCADO` / `APROVADA` sem registro correspondente no servidor). **Mitigacao operacional**: sempre executar `python main.py tudo --limpar-estado` apos um `--reset` do servidor ou restauracao de backup do ERP; idealmente, consultar um endpoint de reconciliacao (`GET`) antes de confiar apenas no checkpoint local.
   - **Cenario 2 (sistema ja possui o registro, mas o estado local foi apagado ou perdido antes do checkpoint)**: o robo reenvia a requisicao; na API do ERP o servidor devolve `HTTP 409`, tratado como sucesso idempotente (`JA_LANCADO`), e no portal o sistema gera o mesmo protocolo deterministico, restaurando a consistencia no `estado.json`. No ERP desktop, a janela de erro `"Pagamento ja lancado"` exige acao manual ou verificacao previa caso o estado local seja perdido.
