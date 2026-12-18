# Harvester Starter Kit

Framework agnóstico de orquestrador para scraping multi-agente, separando **Scouters** (descoberta), **Harvesters** (`agent-browser` / HTTP) e **Curator** (dedup cross-site e síntese analítica pós-coleta) coordenados por um **servidor MCP** zero-dependência em SQLite.

**[English](README.md)** | **[Português (Brasil)](README.pt-br.md)**

[![CI](https://github.com/ye-sandbox/template-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ye-sandbox/template-agent/actions)
[![Starter: Harvester](https://img.shields.io/badge/Starter-Harvester-teal.svg)]()
[![Licença: MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-blue.svg)](LICENSE)

---

## Visão Geral

O starter `harvester` entrega uma base enxuta e independente de runtime (compatível com **T3 Code**, **Codex**, **Antigravity**, **Maestri** ou runners próprios em Python/Node) para coleta orientada a metas em múltiplos sites:

- **Separação em 3 Fases (`Scouters` $\rightarrow$ `Harvesters` $\rightarrow$ `Curator`):**
  1. **Scouters (`.agent/prompts/scouter.md`):** Descobrem e enfileiram URLs candidatas evitando queries já registradas em `scout_queries`.
  2. **Harvesters (`.agent/prompts/worker-{http,browser}.md`):** Consomem a fila atomicamente (`1 tarefa` por invocação), drenando HTTP/auto antes de subir sessões isoladas do `agent-browser` (`--session`) e rebaixando APIs JSON descobertas via `queue_update_tier`.
  3. **Curator (`.agent/prompts/curator.md`):** Acionado pós-scraping quando `unique_results >= curator_volume_threshold` para deduplicar entidades entre domínios (`data/curated.{jsonl,csv}`) e redigir `data/summary.md` via paginação (`results_page`).
- **Fila e Telemetria MCP Zero-Dependência (`scripts/harvester_mcp.py`):** Servidor MCP `stdio` em Python stdlib + SQLite WAL com `wave_start`/`wave_finish`, `queue_enqueue`, `queue_update_tier`, `queue_claim` (lock por domínio + TTL), `results_submit`, `queue_release`, `queue_status`, `results_page` e `export_report` (`jsonl`, `json`, `csv`, `markdown`, `metrics`).
- **Métricas Precisas Pós-Campanha (`data/metrics.json` e `data/report.md`):** `yield_pct` por wave, desfechos e latência `p50`/`p95` por tier, taxa de escalonamento `needs_browser`, desperdício por `empty_claim`, rejeições de schema e taxa de preenchimento por campo em `data.*`.
- **Limites Rígidos de Exaustão (`.agent/SCOPE.md`):** Evita loops infinitos com `scout_target_queue_size`, `max_waves`, `max_workers_per_wave`, `max_concurrent_browsers`, `max_steps_per_worker`, `min_new_yield_pct` e `curator_volume_threshold`.
- **Contrato com Evidência (`schemas/output.schema.json`):** Todo item extraído exige `source_url`, `extracted_at` e `raw_evidence` observada.

## Arquitetura

```mermaid
flowchart TD
    Scope[".agent/SCOPE.md + schemas/output.schema.json"] --> Orch["Orquestrador (Tier Intermediário)"]
    Orch -->|"Fase 1: wave_start('scout')"| Scouters["Scouters (Descoberta)"]
    Scouters -->|"queue_enqueue"| MCP["harvester-queue MCP (SQLite WAL + Locks + Métricas)"]
    Orch -->|"Fase 2: wave_start('harvest')"| Harvesters["Harvesters (Workers HTTP / agent-browser)"]
    MCP <-->|"queue_claim / results_submit / queue_release"| Harvesters
    Orch -->|"Fase 3: export_report(jsonl, csv, markdown, metrics)"| Data["data/results.*, data/report.md, data/metrics.json"]
    Orch -->|"unique_results >= curator_volume_threshold"| Curator["Curator (.agent/prompts/curator.md)"]
    MCP -->|"results_page(include_raw_evidence=false)"| Curator
    Curator --> Curated["data/curated.{jsonl,csv} + data/summary.md"]
```

## Início Rápido

```bash
curl -fsSL https://raw.githubusercontent.com/ye-sandbox/template-agent/harvester/init.sh | bash -s -- meu-projeto-harvester
cd meu-projeto-harvester
./tests/smoke.sh
```
