<p align="center">
  <img src="docs/logo.svg" width="560" alt="git-blame-poet — Dramatic literature from git history" />
</p>

Turn any local file, piped `git blame`, or public GitHub URL into dramatic literature — locally in your browser or terminal with zero API keys.

- **Web app (`web/`)** — runs 100% in-browser via Chrome Built-in AI (Gemini Nano) or WebLLM over WebGPU (`Gemma 3 1B`, `Hermes 3 3B`, `Gemma 4 E2B`). Auto-deploys to GitHub Pages.
- **CLI (`gbp`)** — runs locally with [Ollama](https://ollama.com) (`gemma4`) by default, with optional `gemini` and `openai` extras.
- **Styles** — `shakespeare`, `ramsay`, `nature`, `truecrime`, `sports`, `haiku`, or any custom persona string.

```bash
pip install -e .
# Start Ollama (desktop app or `ollama serve` in another terminal), then:
ollama pull gemma4

gbp src/main.py
gbp -s ramsay https://github.com/owner/repo/blob/main/file.py
gbp -s "Norwegian football commentator" src/main.py
git blame src/index.ts | gbp --raw
```

Preview the web app locally: `python3 -m http.server 8000 -d web`

Optional cloud providers: `pip install -e ".[gemini]"` (`GOOGLE_API_KEY`) or `pip install -e ".[openai]"` (`OPENAI_API_KEY`). Run `gbp --help` for all options.
