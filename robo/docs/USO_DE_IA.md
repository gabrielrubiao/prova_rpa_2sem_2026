# Registro de Uso de IA

Abaixo estão registrados os momentos em que utilizei ferramentas de Inteligência Artificial como apoio técnico para tirar dúvidas, revisar expressões regulares e validar cenários de teste durante o desenvolvimento do projeto:

---

### 1. Estruturação de configuração e variáveis de ambiente
* **Ferramenta:** Google Gemini / Antigravity
* **Pergunta feita:** Como organizar a leitura de variáveis do `.env` com `python-dotenv`, aplicando conversão segura de tipos (`int`, `float`, `bool`) e mascaramento de senhas na exibição pelo terminal?
* **O que aproveitei:** Usei a estrutura sugerida de validação centralizada no `config/settings.py` e adaptei a função de mascaramento para ocultar tokens e senhas ao rodar o comando `config`.

### 2. Expressões regulares para extração de PDFs (`faturas.py`)
* **Ferramenta:** Google Gemini / Antigravity
* **Pergunta feita:** Qual a melhor abordagem em Python com `pypdf` e `regex` para extrair CNPJ, data e valores monetários tanto no padrão brasileiro (`R$ 1.250,00`) quanto no padrão estrangeiro (`USD 1,250.00`) em diferentes leiautes de nota fiscal?
* **O que aproveitei:** Aproveitei os padrões de expressão regular para capturar os formatos de moeda e adaptei a lógica de normalização numérica e detecção de anomalias (como PDFs corrompidos ou sem texto) conforme as regras do enunciado.

### 3. Tratamento de erros e resiliência na integração REST (`erp.py`)
* **Ferramenta:** Google Gemini / Antigravity
* **Pergunta feita:** Como implementar tentativas automáticas (*retry* com *backoff*) usando a biblioteca `requests` para lidar com falhas temporárias (HTTP 429 e 503) e evitar duplicidade de lançamentos?
* **O que aproveitei:** Adaptei o laço de *retry* com pausa progressiva no envio das faturas ao endpoint `/api/lancamentos` e combinei com o controle de idempotência salvo no `estado.json`.

### 4. Boas práticas para automação Web e Desktop (`portal.py` e `desktop.py`)
* **Ferramenta:** Google Gemini / Antigravity
* **Pergunta feita:** Como usar `WebDriverWait` no Selenium para aguardar o carregamento dinâmico de tabelas sem depender de `time.sleep` fixo, e como configurar o `FAILSAFE` no `PyAutoGUI`?
* **O que aproveitei:** Apliquei esperas explícitas (`expected_conditions`) na leitura e aprovação de faturas no portal web e ativei o `FAILSAFE` junto com a captura de evidências antes e depois da digitação no ERP desktop.

### 5. Revisão de casos de borda nos testes unitários (`tests/`)
* **Ferramenta:** Google Gemini / Antigravity
* **Pergunta feita:** Quais cenários de borda devo cobrir com `pytest` para validar regras de CNPJ inválido, datas inválidas e interrupção de lote em erro crítico?
* **O que aproveitei:** Estruturei os testes em `test_lote.py` e `test_faturas.py` cobrindo as validações de formato, limite de alçada e comportamento diante de arquivo de lote ausente.
