# Harvester Starter Kit

Framework agnóstico de orquestrador para scraping multi-agente, separando **Scouters** (descoberta de sites) e **Harvesters** (`agent-browser` / HTTP) coordenados por um **servidor MCP** zero-dependência em SQLite.

**[English](README.md)** | **[Português (Brasil)](README.pt-br.md)**

[![CI](https://github.com/ye-sandbox/template-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ye-sandbox/template-agent/actions)
[![Starter: Harvester](https://img.shields.io/badge/Starter-Harvester-teal.svg)]()
[![Licença: MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-blue.svg)](LICENSE)

---

## Visão Geral

O starter `harvester` entrega uma base enxuta e independente de runtime (compatível com **T3 Code**, **Codex**, **Antigravity**, **Maestri** ou runners próprios em Python/Node) para coleta orientada a metas em múltiplos sites:

- **Separação Scouters vs. Harvesters:** Quando não há lista fechada de URLs, **Scouters** (`.agent/prompts/scouter.md`) buscam e enfileiram sites primeiro; depois **Harvesters** (`.agent/prompts/worker-{http,browser}.md`) consomem a fila atomicamente.
- **Fila MCP Zero-Dependência (`scripts/harvester_mcp.py`):** Servidor MCP `stdio` em Python stdlib + SQLite WAL com `queue_enqueue`, `queue_claim` (lock por domínio + TTL), `results_submit` (validação de schema + dedup), `queue_release`, `queue_status` e `export_report`.
- **Controle de Custo por Tier:** Um Orquestrador (modelo intermediário) planeja ondas, controla orçamento e valida cobertura; workers leves (ex.: Luna / Haiku) executam descoberta e extração focadas.
- **Escada de Ferramentas (`.agent/TOOLS.md`):** Prioriza descoberta e HTTP leve antes de subir o `agent-browser` (`snapshot -i -c`, `diff snapshot`, `batch --bail` e atalho via XHR/Fetch).
- **Limites Rígidos de Exaustão (`.agent/SCOPE.md`):** Evita loops infinitos com `scout_target_queue_size`, `max_waves`, `max_workers_per_wave`, `max_concurrent_browsers`, `max_steps_per_worker` e retorno decrescente.
- **Contrato com Evidência (`schemas/output.schema.json`):** Todo item extraído exige `source_url`, `extracted_at` e `raw_evidence` observada.

## Arquitetura

```mermaid
flowchart TD
    Scope[".agent/SCOPE.md + schemas/output.schema.json"] --> Orch["Orquestrador (Tier Intermediário)"]
    Orch -->|"Fase 1: Sem lista de URLs"| Scouters["Scouters (Descoberta — Baixo Custo)"]
    Scouters -->|"queue_enqueue"| MCP["harvester-queue MCP (SQLite WAL + Lock de Domínio)"]
    Orch -->|"Fase 2: Fila pronta"| Harvesters["Harvesters (Workers HTTP / agent-browser)"]
    MCP <-->|"queue_claim / results_submit / queue_release"| Harvesters
    MCP -->|"queue_status / export_report"| Orch
```

## Início Rápido

```bash
curl -fsSL https://raw.githubusercontent.com/ye-sandbox/template-agent/harvester/init.sh | bash -s -- meu-projeto-harvester
cd meu-projeto-harvester
./tests/smoke.sh
```
