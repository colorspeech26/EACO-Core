# User guide

## Open the interface
1. For a quick preview, extract the ZIP and open `ui/dashboard.en.html` in a browser. This self-contained snapshot shows results calculated from bundled synthetic fixtures and two explicitly marked public disclosures.
2. For computation, install Python 3.12 and run:
   ```bash
   python -m pip install -r requirements.txt
   python dashboard.py
   ```
3. Open http://127.0.0.1:8765/en. Click **Re-run fixed fixtures** to recompute the thirteen screens on the CPU. The application does not accept uploads or user site data. To view the Chinese version, use the language link.
4. Use **Filter by decision area** to inspect capacity, orders, compute–grid, commercial accounting or public evidence. **Export displayed results** downloads the localized view as JSON.
5. The historical table is a fixed derived replay summary, not recomputed by the demo. All commercial gates remain unverified.

## CLI and regression
```bash
python demo.py
python -m unittest discover -s tests -v
python build_dashboards.py
```
The last command rebuilds both static pages from the same Python calculation. Stop the local demo with Ctrl+C. The server binds to loopback only; do not expose it on a network or treat the display as a capacity guarantee, quote or operating command.
