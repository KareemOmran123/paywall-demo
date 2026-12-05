# Database Paywall Demo

A small, dependency-free demo showing how a backend can keep database diagnostic results behind a paywall.

The app lets a visitor:

- Download a sample SQL Server diagnostic script.
- Simulate uploading diagnostic output and generating a report.
- See a free summary while the full findings and repair script remain protected.
- Simulate a payment to unlock and download the private results.
- Watch temporary report data expire and be deleted automatically.

Reports are stored only in server memory and are associated with an anonymous browser cookie. Payment and report generation are simulated; there is no real payment provider, database, or file upload yet.

## Run locally

You need Python 3. No third-party packages are required.

1. Clone or download this repository.
2. Open a terminal in the repository folder.
3. Start the server:

   ```bash
   python server.py
   ```

4. Open [http://localhost:8000](http://localhost:8000) in your browser.

Press `Ctrl+C` in the terminal to stop the server. Restarting the server clears all reports stored in memory.
