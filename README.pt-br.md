# Harvester Starter Kit

Framework agnóstico de orquestrador para scraping multi-agente, combinando um Orquestrador intermediário com workers de baixo custo (`agent-browser` / HTTP), limites rígidos de exaustão e contrato JSON com evidência obrigatória.

**[English](README.md)** | **[Português (Brasil)](README.pt-br.md)**

[![CI](https://github.com/ye-sandbox/template-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ye-sandbox/template-agent/actions)
[![Starter: Harvester](https://img.shields.io/badge/Starter-Harvester-teal.svg)]()
[![Licença: MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-blue.svg)](LICENSE)

---

## Visão Geral

O starter `harvester` entrega uma base enxuta e independente de runtime (compatível com **T3 Code**, **Codex**, **Antigravity**, **Maestri** ou runners próprios em Python/Node) para coleta orientada a metas em múltiplos sites:

- **Controle de Custo por Tier de Modelo:** Um Orquestrador (modelo intermediário) planeja ondas, controla orçamento e valida cobertura; workers leves (ex.: Luna / Haiku) executam extrações focadas por site/lugar.
- **Escada de Ferramentas (`.agent/TOOLS.md`):** Prioriza descoberta e HTTP leve antes de subir o `agent-browser` (`snapshot -i -c`, `diff snapshot`, `batch --bail` e atalho via XHR/Fetch).
- **Limites Rígidos de Exaustão (`.agent/SCOPE.md`):** Evita loops infinitos com `max_waves`, `max_workers_per_wave`, `max_concurrent_browsers`, `max_steps_per_worker` e critério de retorno decrescente.
- **Anti-Ban e Isolamento de Sessão:** Exige `--session` exclusivo por worker, `close` obrigatório, no máximo 1 worker de browser por domínio e circuit breaker imediato em CAPTCHAs ou `401`/`403`/`429` consecutivos.
- **Contrato com Evidência (`schemas/output.schema.json`):** Todo item extraído exige `source_url`, `extracted_at` e `raw_evidence` observada.

## Arquitetura

```mermaid
flowchart TD
    Scope[".agent/SCOPE.md + schemas/output.schema.json"] --> Orch["Orquestrador (Tier Intermediário)"]
    Orch -->|"1. Particiona por domínio/alvo"| Frontier["data/frontier.jsonl"]
    Frontier -->|"Estático / SSR / API"| HttpWorker["HTTP Worker (Tier Baixo Custo)"]
    Frontier -->|"JS / SPA / Interativo"| BrowserWorker["Browser Worker (Tier Baixo Custo + agent-browser)"]
    HttpWorker -->|"JSONL"| Validate["Validação de Schema e Dedup"]
    BrowserWorker -->|"JSONL + close --session"| Validate
    Validate --> Results["data/results.jsonl"]
    Results -->|"Checa cobertura / Próxima onda ou Parar"| Orch
```

## Início Rápido

```bash
curl -fsSL https://raw.githubusercontent.com/ye-sandbox/template-agent/harvester/init.sh | bash -s -- meu-projeto-harvester
cd meu-projeto-harvester
./tests/smoke.sh
```
