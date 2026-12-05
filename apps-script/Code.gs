// Stock & Crypto Board: Google Apps Script timer for the "Update stocks" GitHub workflow.
// Paste this whole file into your Apps Script project (script.google.com), save it, set the GITHUB_TOKEN
// script property, and attach a time-driven trigger (every 15 minutes) to triggerStocks.
// See README, "Timing (Google Apps Script)".

const STOCKS_REPO = "mzaiger/Stocks";   // your GitHub repo: owner/repo

// Your 15-minute trigger runs this one. It sends the event on EVERY tick, day and night, weekends and holidays included:
// crypto never closes, so every run has crypto to do. The Python side (stocks.py, session_of) checks the real Eastern time and
// skips the stock half when no stock session is open (overnight, pre-market, regular hours and after-hours; holidays and the
// 8 to 9 PM pause included), so the stock schedule lives in one place only and there is nothing to keep in sync here.
function triggerStocks() {
  sendStocksDispatch_({ event_type: "trigger-stocks-pull" });
}

// Optional: run this by hand once to test. It works even when the market is closed (the workflow gets force = true).
function testStocks() {
  sendStocksDispatch_({ event_type: "trigger-stocks-pull", client_payload: { force: true } });
}

function sendStocksDispatch_(body) {
  const token = PropertiesService.getScriptProperties().getProperty("GITHUB_TOKEN");
  const res = UrlFetchApp.fetch("https://api.github.com/repos/" + STOCKS_REPO + "/dispatches", {
    method: "POST",
    headers: {
      "Authorization": "Bearer " + token,
      "Accept": "application/vnd.github.v3+json",
      "User-Agent": "Google-Apps-Script-Automation"
    },
    contentType: "application/json",
    payload: JSON.stringify(body),
    muteHttpExceptions: true
  });
  const code = res.getResponseCode();
  Logger.log(code === 204 ? "Stocks workflow dispatched." : "Dispatch failed, HTTP " + code + ": " + res.getContentText());   // 401/403 = token, 404 = repo name or token access
}
