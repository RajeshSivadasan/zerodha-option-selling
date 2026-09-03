from flask import Flask, request, jsonify, render_template_string, redirect, url_for, session, flash, send_file
import configparser
import os
import glob
import subprocess
import re
from datetime import datetime
from collections import defaultdict

app = Flask(__name__)
app.secret_key = 'your_secret_key_here'  # Change this!
INI_FILE = r'kite_options_sell.ini'
LOG_DIR = os.environ.get('KITE_LOG_DIR', './log')
DASHBOARD_REFRESH_SECONDS = 120  # 3 minutes

# --- Simple Auth ---
USERNAME = 'admin'
PASSWORD = '9922902281'  # Change this!

def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated

# --- Config helpers ---
def load_config():
    config = configparser.ConfigParser()
    config.optionxform = str
    config.read(INI_FILE)
    return config

def save_config(config):
    with open(INI_FILE, 'w') as configfile:
        config.write(configfile)

def get_user_sections(config):
    return [s for s in config.sections() if s.startswith('user-')]

# --- HTML Templates (Bootstrap styled, edit only) ---
TEMPLATE_INDEX = """
<!doctype html>
<html lang="en">
<head>
  <title>Kite Config Editor</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
</head>
<body class="bg-light">
<div class="container mt-4">

  <div class="d-flex justify-content-between align-items-center mb-4">
    <h2 class="mb-0">Kite Config Editor</h2>
    <a href="{{ url_for('logout') }}" class="btn btn-secondary btn-sm">Logout</a>
  </div>

  {% with messages = get_flashed_messages() %}
    {% if messages %}
      <div class="alert alert-warning">
        {% for msg in messages %}<div>{{msg|safe}}</div>{% endfor %}
      </div>
    {% endif %}
  {% endwith %}

  <ul class="list-group">
    <li class="list-group-item"><a href="{{ url_for('show_info') }}">Edit [info]</a></li>
    <li class="list-group-item"><a href="{{ url_for('show_realtime') }}">Edit [realtime]</a></li>
    <li class="list-group-item"><a href="{{ url_for('list_users_html') }}">Edit Users</a></li>
    <li class="list-group-item"><a href="{{ url_for('dashboard') }}">Algo Dashboard</a></li>
  </ul>

  <div class="mt-3 d-flex gap-2 flex-wrap">
    <form action="{{ url_for('show_log') }}" method="get">
      <button type="submit" class="btn btn-info">Show Latest Log File</button>
    </form>

    <form action="{{ url_for('download_log') }}" method="get">
      <button type="submit" class="btn btn-success">Download Latest Log File</button>
    </form>

    <form action="{{ url_for('rerun_program') }}" method="post" onsubmit="return confirm('Are you sure you want to rerun the program?');">
      <button type="submit" class="btn btn-danger">Rerun Program</button>
    </form>
  </div>

</div>
</body>
</html>
"""

TEMPLATE_SECTION = """
<!doctype html>
<html lang="en">
<head>
  <title>Edit Section</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
</head>
<body class="bg-light">
<div class="container mt-4">
  <h2>Edit Section [{{ section }}]</h2>
  <form method="post">
    <table class="table table-bordered bg-white">
      <thead>
        <tr><th>Key</th><th>Value</th></tr>
      </thead>
      <tbody>
      {% for k, v in data.items() %}
      <tr>
        <td><input type="text" class="form-control" name="key_{{loop.index0}}" value="{{k}}" readonly></td>
        <td><input type="text" class="form-control" name="val_{{loop.index0}}" value="{{v}}"></td>
      </tr>
      {% endfor %}
      </tbody>
    </table>
    <input type="hidden" name="total" value="{{data|length}}">
    <button type="submit" name="save" value="1" class="btn btn-primary">Save Changes</button>
    <a href="{{ url_for('index') }}" class="btn btn-secondary">Back</a>
  </form>
</div>
</body>
</html>
"""

TEMPLATE_USERS = """
<!doctype html>
<html lang="en">
<head>
  <title>Edit Users</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
</head>
<body class="bg-light">
<div class="container mt-4">
  <h2>User Sections</h2>
  <ul class="list-group mb-3">
    {% for section in users %}
      <li class="list-group-item d-flex justify-content-between align-items-center">
        <a href="{{ url_for('edit_user', username=section[5:]) }}">{{ section }}</a>
      </li>
    {% endfor %}
  </ul>
  <a href="{{ url_for('index') }}" class="btn btn-secondary">Back</a>
</div>
</body>
</html>
"""

TEMPLATE_EDIT_USER = """
<!doctype html>
<html lang="en">
<head>
  <title>Edit User</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
</head>
<body class="bg-light">
<div class="container mt-4">
  <h2>Edit User [user-{{ username }}]</h2>
  <form method="post">
    <table class="table table-bordered bg-white">
      <thead>
        <tr><th>Key</th><th>Value</th></tr>
      </thead>
      <tbody>
      {% for k, v in data.items() %}
      <tr>
        <td><input type="text" class="form-control" name="key_{{loop.index0}}" value="{{k}}" readonly></td>
        <td><input type="text" class="form-control" name="val_{{loop.index0}}" value="{{v}}"></td>
      </tr>
      {% endfor %}
      </tbody>
    </table>
    <input type="hidden" name="total" value="{{data|length}}">
    <button type="submit" name="save" value="1" class="btn btn-primary">Save Changes</button>
    <a href="{{ url_for('list_users_html') }}" class="btn btn-secondary">Back</a>
  </form>
</div>
</body>
</html>
"""

TEMPLATE_LOGIN = """
<!doctype html>
<html lang="en">
<head>
  <title>Login</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
</head>
<body class="bg-light">
<div class="container mt-5" style="max-width:400px;">
  <h2 class="mb-4">Login</h2>
  <form method="post">
    <div class="mb-3">
      <label class="form-label">Username:</label>
      <input type="text" class="form-control" name="username">
    </div>
    <div class="mb-3">
      <label class="form-label">Password:</label>
      <input type="password" class="form-control" name="password">
    </div>
    <button type="submit" class="btn btn-primary">Login</button>
  </form>
</div>
</body>
</html>
"""


# --- Dashboard helpers ---
def get_latest_log_file():
    """Return the newest .log file from LOG_DIR, or None if not available."""
    log_files = sorted(
        glob.glob(os.path.join(LOG_DIR, "*.log")),
        key=os.path.getmtime,
        reverse=True
    )
    return log_files[0] if log_files else None


def safe_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def safe_int(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def parse_log_datetime(line):
    # Log format starts like: 2026-06-04 09:20:04.128565|...
    try:
        return datetime.strptime(line.split('|', 1)[0], "%Y-%m-%d %H:%M:%S.%f")
    except Exception:
        return None


def read_latest_log_tail(max_chars=500000):
    """Read only the tail of the latest log for dashboard performance."""
    log_file = get_latest_log_file()
    if not log_file:
        return None, ""
    try:
        with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_chars))
            return log_file, f.read()
    except Exception as exc:
        return log_file, f"Error reading log file: {exc}"


def parse_dashboard_data():
  """Parse latest algo log and return dashboard-friendly summary data."""
  log_file = get_latest_log_file()

  # Read a small header (first N lines) and a larger tail to catch EOD/final prints.
  first_lines = ""
  last_part = ""
  if log_file:
    try:
      with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
        for _ in range(300):
          try:
            first_lines += next(f)
          except StopIteration:
            break
    except Exception:
      first_lines = ""

    try:
      # Increase tail window to capture end-of-day/final-position blocks
      with open(log_file, "rb") as f:
        size = os.path.getsize(log_file)
        f.seek(max(0, size - 500000))
        last_part = f.read().decode("utf-8", "ignore")
    except Exception:
      last_part = ""

  content = first_lines + "\n" + last_part

    
  lines = content.splitlines()

  users = defaultdict(lambda: {
        "login": "-",
        "trading": "-",
        "auto_profit_booking": "-",
        "mkt_opn_orders_enabled": "-",
        "latest_mtm": 0.0,
        "realised": 0.0,
        "net_position": 0,
        "last_seen": "",
        "order_attempts": 0,
        "order_errors": 0,
        "status": "secondary",
    })

  mtm_series = []
  order_attempts = []
  order_errors = []
  profit_checks = []
  alerts = []
  market = {
      "nifty_atm": None,
      "sensex_atm": None,
      "india_vix": None,
      "nifty_open_change": None,
      "selected_ce": None,
      "selected_pe": None,
      "current_expiry": None,
      "next_expiry": None,
      "version": None,
      "algo_start_time": None,
      "last_log_time": None,
      "log_file": os.path.basename(log_file) if log_file else "No log file found",
  }

  last_order_by_user = {}

  for line in lines:
      ts = parse_log_datetime(line)
      ts_text = ts.strftime("%H:%M") if ts else ""
      if ts_text:
          market["last_log_time"] = ts_text

      user_match = re.search(r"\|\[([^\]]+)\]\|", line)
      user = user_match.group(1) if user_match else None

      if "Starting Algo" in line:
          # market["algo_start_time"] = line.split('|', 1)[0]
          market["algo_start_time"] = line.split('|', 1)[0].split('.')[0].strip()
          v = re.search(r"Starting Algo \((.*?)\)", line)
          if v:
              market["version"] = v.group(1)

      m = re.search(r"Nifty ATM : (\d+) Sensex ATM : (\d+) India VIX : ([\d.]+)", line)
      if m:
          market["nifty_atm"] = safe_int(m.group(1))
          market["sensex_atm"] = safe_int(m.group(2))
          market["india_vix"] = safe_float(m.group(3))

      m = re.search(r"next_expiry_date = ([\d-]+)", line)
      if m:
          market["next_expiry"] = m.group(1)
      m = re.search(r"curr_expiry_date = ([\d-]+)", line)
      if m:
          market["current_expiry"] = m.group(1)

      m = re.search(r"Nifty change points at market open = ([\-\d.]+).*CE: (\S+) and PE: (\S+)", line)
      if m:
          market["nifty_open_change"] = safe_float(m.group(1))
          market["selected_ce"] = m.group(2)
          market["selected_pe"] = m.group(3)

      if user:
          users[user]["last_seen"] = ts_text or users[user]["last_seen"]

      if "User Logged in successfully" in line and user:
          users[user]["login"] = "OK"
      if "Logged in successfully" in line and user:
          users[user]["login"] = "OK"
      if "active in Trading" in line:
          m = re.search(r"User (\S+) is active in Trading", line)
          if m:
              users[m.group(1)]["trading"] = "ENABLED"

      # Capture user status lines logged explicitly from the main script and both
      # legacy/newer process-order logs where the setting is emitted on the same line.
      m = re.search(r"\[(.*?)\].*user_status:\s*auto_profit_booking=(\d+)\s+mkt_opn_orders_enabled=(\d+)", line)
      if m:
          users[m.group(1)]["auto_profit_booking"] = "ON" if m.group(2) == "1" else "OFF"
          users[m.group(1)]["mkt_opn_orders_enabled"] = "ON" if m.group(3) == "1" else "OFF"

      for status_name, field_name in [
          ("auto_profit_booking", "auto_profit_booking"),
          ("mkt_opn_orders_enabled", "mkt_opn_orders_enabled"),
      ]:
          m = re.search(rf"\[(.*?)\].*(?:book_profit|process_orders)\(\):\s*{re.escape(status_name)}=(\d+)", line)
          if m:
              users[m.group(1)][field_name] = "ON" if m.group(2) == "1" else "OFF"

      user_cfg_matches = list(re.finditer(r"'userid_masked': '([^']+)'", line))
      for idx, cfg_match in enumerate(user_cfg_matches):
          user_cfg_name = cfg_match.group(1)
          end_index = user_cfg_matches[idx + 1].start() if idx + 1 < len(user_cfg_matches) else len(line)
          cfg_chunk = line[cfg_match.start():end_index]

          cfg_auto_profit = re.search(r"(?:'auto_profit_booking'\s*:\s*|\bauto_profit_booking\s*=\s*)(\d+)", cfg_chunk)
          if cfg_auto_profit:
              users[user_cfg_name]["auto_profit_booking"] = "ON" if cfg_auto_profit.group(1) == "1" else "OFF"

          cfg_market_open = re.search(r"(?:'mkt_opn_orders_enabled'\s*:\s*|\bmkt_opn_orders_enabled\s*=\s*)(\d+)", cfg_chunk)
          if cfg_market_open:
              users[user_cfg_name]["mkt_opn_orders_enabled"] = "ON" if cfg_market_open.group(1) == "1" else "OFF"

      m = re.search(r"\[(.*?)\].*mtm = ([\-\d.]+) Realised = ([\-\d.]+) net_position = ([\-\d.]+)", line)
      if m:
          client = m.group(1)
          mtm = safe_float(m.group(2))
          realised = safe_float(m.group(3))
          net_position = safe_int(m.group(4))
          users[client]["latest_mtm"] = mtm
          users[client]["realised"] = realised
          users[client]["net_position"] = net_position
          mtm_series.append({
              "time": ts_text,
              "client": client,
              "mtm": mtm,
              "realised": realised,
              "net_position": net_position,
          })

      m = re.search(r"\[(.*?)\].*place_order\(\): Placing order : tradingsymbol=(.*?), qty=(\d+), limit_price=([\d.]+), transaction_type=(\w+)", line)
      if m:
          client = m.group(1)
          order = {
              "time": ts_text,
              "client": client,
              "tradingsymbol": m.group(2),
              "qty": safe_int(m.group(3)),
              "limit_price": safe_float(m.group(4)),
              "transaction_type": m.group(5),
          }
          order_attempts.append(order)
          last_order_by_user[client] = order
          users[client]["order_attempts"] += 1

      m = re.search(r"\[(.*?)\].*place_order\(\): Error placing order\. (.*)", line)
      if m:
          client = m.group(1)
          last_order = last_order_by_user.get(client, {})
          err = {
              "time": ts_text,
              "client": client,
              "error": m.group(2),
              "tradingsymbol": last_order.get("tradingsymbol", ""),
              "qty": last_order.get("qty", ""),
              "limit_price": last_order.get("limit_price", ""),
              "transaction_type": last_order.get("transaction_type", ""),
          }
          order_errors.append(err)
          users[client]["order_errors"] += 1

      # # Match book_profit_PERC() log lines (and tolerate both 'tradingsymbol' and 'opt.tradingsymbol')
      # m = re.search(r"\[(.*?)\].*book_profit_PERC\(\):\s*exchange=(\S+)\s+(?:opt\.)?tradingsymbol=(\S+)\s+opt.quantity=([\-\d.]+)\s+qty=([\d.]+)\s+opt.ltp=([\-\d.]+).*?opt.mtm=([\-\d.]+).*?opt.profit_target_amt=([\-\d.]+)", line)
      # if m:
      #     mtm = safe_float(m.group(7))
      #     target = safe_float(m.group(8))
      #     progress = round((mtm / target) * 100, 2) if target else 0
      #     profit_checks.append({
      #         "time": ts_text,
      #         "client": m.group(1),
      #         "exchange": m.group(2),
      #         "tradingsymbol": m.group(3),
      #         "quantity": safe_int(m.group(4)),
      #         "book_qty": safe_int(m.group(5)),
      #         "ltp": safe_float(m.group(6)),
      #         "mtm": mtm,
      #         "target": target,
      #         "progress": progress,
      #     })
      # else:
      # Fallback: parse "Current Position :" lines emitted by process_orders()
      m2 = re.search(r"\[(.*?)\].*book_profit\(\):\s*Current Position\s*:\s*tradingsymbol=(\S+)\s+opt.quantity=([\-\d.]+)\s+opt.ltp=([\-\d.]+).*?opt.mtm=([\-\d.]+).*?opt.profit_target_amt=([\-\d.]+).*?opt.loss_limit_amt=([\-\d.]+)", line)
      if m2:
          client = m2.group(1)
          trad = m2.group(2)
          qty = safe_int(m2.group(3))
          ltp = safe_float(m2.group(4))
          mtm_val = safe_float(m2.group(5))
          target = safe_float(m2.group(6))
          loss_limit = safe_float(m2.group(7))
          progress = round((mtm_val / target) * 100, 2) if target else 0
          profit_checks.append({
              "time": ts_text,
              "client": client,
              "exchange": "",
              "tradingsymbol": trad,
              "quantity": qty,
              "book_qty": abs(qty),
              "ltp": ltp,
              "mtm": mtm_val,
              "target": target,
              "loss_limit": -loss_limit,
              "progress": progress,
          })

  # Keep latest profit check per client + symbol only.
  latest_profit = {}
  for row in profit_checks:
      latest_profit[(row["client"], row["tradingsymbol"])] = row
  profit_checks = list(latest_profit.values())

  # Compute total MTM per client and build subtotal rows
  totals_by_client = defaultdict(float)
  for row in profit_checks:
    totals_by_client[row["client"]] += row.get("mtm", 0)

  ordered_checks = []
  for client in sorted({r["client"] for r in profit_checks}):
    client_rows = [r for r in profit_checks if r["client"] == client]
    client_rows = sorted(client_rows, key=lambda x: x.get("tradingsymbol", ""))
    for r in client_rows:
      ordered_checks.append({**r, "is_subtotal": False})
    ordered_checks.append({
      "client": client,
      "tradingsymbol": "Subtotal",
      "quantity": "",
      "ltp": "",
      "mtm": totals_by_client.get(client, 0),
      "target": "",
      "loss_limit": "",
      "progress": "",
      "is_subtotal": True,
    })
  profit_checks = ordered_checks

  user_rows = []
  for client, data in sorted(users.items()):
      if data["order_errors"] > 0:
          data["status"] = "danger"
          alerts.append(f"{client}: {data['order_errors']} order error(s) found")
      elif data["auto_profit_booking"] == "OFF":
          data["status"] = "warning"
          alerts.append(f"{client}: Auto profit booking is OFF")
      elif data["mkt_opn_orders_enabled"] == "OFF":
          data["status"] = "warning"
          alerts.append(f"{client}: Market Open Orders disabled")
      elif data["trading"] == "-":
          data["status"] = "secondary"
      else:
          data["status"] = "success"
      row = {"client": client, **data}
      user_rows.append(row)

  summary = {
      "clients": len(user_rows),
      "logged_in": sum(1 for u in user_rows if u["login"] == "OK"),
      "trading_enabled": sum(1 for u in user_rows if u["trading"] == "ENABLED"),
      # "total_mtm": round(sum(u["latest_mtm"] for u in user_rows), 2), 
      "total_mtm": round(sum(totals_by_client.values()), 2),
      "total_realised": round(sum(u["realised"] for u in user_rows), 2),
      "total_net_position": sum(u["net_position"] for u in user_rows),
      "order_attempts": len(order_attempts),
      "order_errors": len(order_errors),
      "refresh_seconds": DASHBOARD_REFRESH_SECONDS,
  }

  return {
      "summary": summary,
      "market": market,
      "users": user_rows,
      "mtm_series": mtm_series[-300:],
      "order_attempts": order_attempts[-100:],
      "order_errors": order_errors[-100:],
      # Keep the ordering produced above (client rows followed by Subtotal row)
      # rather than re-sorting which can move the Subtotal row into the
      # alphabetical symbol order for the client.
      "profit_checks": profit_checks,
      "alerts": alerts[:20],
    }


TEMPLATE_DASHBOARD = """  
<!doctype html>
<html lang="en">
<head>
  <title>Algo Dashboard</title>
  <meta http-equiv="refresh" content="{{ data.summary.refresh_seconds }}">
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    .metric-card { min-height: 110px; }
    .metric-value { font-size: 1.7rem; font-weight: 700; }
    .small-muted { font-size: 0.85rem; color: #6c757d; }
    .table-sm td, .table-sm th { font-size: 0.88rem; }
  </style>
</head>
<body class="bg-light">
<div class="container-fluid bg-body-secondary">
  <div class="d-flex justify-content-between align-items-center mb-3">
    <div>
      <h2 class="mb-0 mt-2">Algo Dashboard</h2>
      <div class="small-muted"><b>Algo Version:</b> {{ data.market.version or '-' }} | <b>Started:</b> {{ data.market.algo_start_time or '-' }} | <b>Auto refresh every:</b> {{ data.summary.refresh_seconds // 60 }} minutes | <b>Log:</b> {{ data.market.log_file }} | <b>Last log time:</b> {{ data.market.last_log_time or '-' }}| <b>Nifty Gap:</b> {{ data.market.nifty_open_change or '-' }}</div>
    </div>
    <div class="d-flex gap-2">
    <button onclick="window.location.reload();"
            class="btn btn-warning btn-sm">
        ⟳ Refresh Dashboard
    </button>

      <a href="{{ url_for('dashboard_data') }}" class="btn btn-outline-info btn-sm" target="_blank">JSON</a>
      <a href="{{ url_for('show_log') }}" class="btn btn-outline-secondary btn-sm">Show Log</a>
      <a href="{{ url_for('index') }}" class="btn btn-secondary btn-sm">Back</a>
    </div>
  </div>

  <div class="row g-3 mb-3">
    <div class="col-md-2"><div class="card metric-card"><div class="card-body"><div class="small-muted">Clients</div><div class="metric-value">{{ data.summary.clients }}</div></div></div></div>
    <div class="col-md-2"><div class="card metric-card"><div class="card-body"><div class="small-muted">Trading Enabled</div><div class="metric-value">{{ data.summary.trading_enabled }}</div></div></div></div>
    <div class="col-md-2"><div class="card metric-card"><div class="card-body"><div class="small-muted">Total MTM</div><div class="metric-value {% if data.summary.total_mtm < 0 %}text-danger{% else %}text-success{% endif %}">₹{{ data.summary.total_mtm | currency }}</div></div></div></div>
    <div class="col-md-2"><div class="card metric-card"><div class="card-body"><div class="small-muted">Net Position</div><div class="metric-value">{{ data.summary.total_net_position }}</div></div></div></div>
    <div class="col-md-2"><div class="card metric-card"><div class="card-body"><div class="small-muted">Order Errors</div><div class="metric-value {% if data.summary.order_errors > 0 %}text-danger{% else %}text-success{% endif %}">{{ data.summary.order_errors }}</div></div></div></div>
  </div>

  <div class="row g-3 mb-3">
    <div class="col-md-6">
      <div class="card"><div class="card-header fw-bold bg-primary-subtle">Client MTM Trend</div><div class="card-body">
      <canvas id="mtmChart" style="width:100%; display:block;"></canvas></div></div>
    </div>

    <div class="col-md-6">
      <div class="card" id="profitProgressCard"><div class="card-header fw-bold bg-primary-subtle">Current Positions</div><div class="card-body table-responsive">
        <table class="table table-sm table-bordered">
          <thead class="table-light"><tr><th>Client</th><th>Symbol</th>
          <th class="text-center">Qty</th>
          <th class="text-end">LTP</th>
          <th class="text-end">MTM</th>
          <th class="text-end">Profit Target</th>
          <th class="text-end">Loss Limit</th>
          <th class="text-end">Progress</th></tr></thead>
          <tbody>
          {% for p in data.profit_checks %}
            {% if p.is_subtotal %}
              <tr class="table-secondary">
                <td><strong>{{ p.client }}</strong></td>
                <td><strong>Subtotal</strong></td>
                <td></td>
                <td></td>
                <td class="text-end {% if p.mtm < 0 %}text-danger{% elif p.mtm > 0 %}text-success{% endif %}"><strong>₹{{ p.mtm | currency }}</strong></td>
                <td></td>
                <td></td>
                <td></td>
              </tr>
            {% else %}
              <tr>
              <td>{{ p.client }}</td>
              <td>{{ p.tradingsymbol }}</td>
              <td class="text-center">{{ p.quantity }}</td>
              <td class="text-end">{{ p.ltp }}</td>
              <td class="text-end {% if p.mtm < 0 %}text-danger{% elif p.mtm > 0 %}text-success{% endif %}">₹{{ p.mtm | currency }}</td>
              <td class="text-end">₹{{ p.target | currency }}</td>
              <td class="text-end">₹{{ p.loss_limit | currency }}</td>
              <td class="text-end {% if p.mtm < 0 %}text-danger{% elif p.mtm > 0 %}text-success{% endif %}">{{ p.progress }}%</td>
              </tr>
            {% endif %}
          {% endfor %}
          </tbody>
        </table>
      </div></div>
    </div>
  </div>

  {% if data.alerts %}
  <div class="alert alert-warning">
    <strong>Alerts:</strong>
    {% for alert in data.alerts %}<div>{{ alert }}</div>{% endfor %}
  </div>
  {% endif %}

  <div class="card mb-3">
    <div class="card-header fw-bold bg-primary-subtle">Client Status</div>
    <div class="card-body table-responsive">
      <table class="table table-sm table-bordered align-middle">
        <thead class="table-light"><tr><th>Client</th><th>Login</th><th>Trading</th><th>Market Open</th><th>Auto Profit</th><th class="text-end">Latest MTM</th><th class="text-end">Realised</th><th class="text-center">Net Position</th><th>Orders</th><th>Errors</th><th>Last Seen</th></tr></thead>
        <tbody>
        {% for u in data.users %}
          <tr class="table-{{ u.status }}">
            <td><strong>{{ u.client }}</strong></td><td>{{ u.login }}</td>
            <td>{{ u.trading }}</td><td>{{ u.mkt_opn_orders_enabled }}</td><td>{{ u.auto_profit_booking }}</td>
            <td class="text-end {% if u.latest_mtm < 0 %}text-danger{% elif u.latest_mtm > 0 %}text-success{% endif %}">₹{{ "{:,.0f}".format(u.latest_mtm) }}</td>
            <td class="text-end {% if u.realised < 0 %}text-danger{% elif u.realised > 0 %}text-success{% endif %}">₹{{ "{:,.0f}".format(u.realised) }}</td>
            <td class="text-center">{{ u.net_position }}</td>
            <td>{{ u.order_attempts }}</td>
            <td>{{ u.order_errors }}</td>
            <td>{{ u.last_seen }}</td>
          </tr>
        {% endfor %}
        </tbody>
      </table>
    </div>
  </div>

  <div class="row g-3">
    <div class="col-md-6">
      <div class="card"><div class="card-header fw-bold bg-primary-subtle">Order Errors</div><div class="card-body table-responsive">
        <table class="table table-sm table-bordered">
          <thead class="table-light"><tr><th>Time</th><th>Client</th><th>Symbol</th><th>Qty</th><th>Price</th><th>Error</th></tr></thead>
          <tbody>{% for e in data.order_errors %}<tr><td>{{ e.time }}</td><td>{{ e.client }}</td><td>{{ e.tradingsymbol }}</td><td>{{ e.qty }}</td><td>{{ e.limit_price }}</td><td>{{ e.error }}</td></tr>{% endfor %}</tbody>
        </table>
      </div></div>
    </div>
    
  </div>
</div>
<script>
const mtmRows = {{ data.mtm_series|tojson }};
const clients = [...new Set(mtmRows.map(r => r.client))];
const labels = [...new Set(mtmRows.map(r => r.time))];
const datasets = clients.map(client => ({
  label: client,
  data: labels.map(t => {
    const r = [...mtmRows].reverse().find(x => x.client === client && x.time === t);
    return r ? r.mtm : null;
  }),
  spanGaps: true,
  tension: 0.25
}));

// Adjust the MTM chart container height to match the Profit Target Progress card body
const mtmChartElem = document.getElementById('mtmChart');
const profitCard = document.getElementById('profitProgressCard');

function setMtmChartHeight() {
  if (profitCard && mtmChartElem) {
    const profitBody = profitCard.querySelector('.card-body');
    const mtmCard = mtmChartElem.closest('.card');
    const mtmCardBody = mtmCard ? mtmCard.querySelector('.card-body') : null;

    // Use the inner card-body height (excludes header) so we don't double-count headers
    const calculatedHeight  = profitBody ? profitBody.clientHeight : (profitCard.clientHeight - (profitCard.querySelector('.card-header')?.clientHeight || 0));
    const h = Math.max(calculatedHeight, 90); // minimum height 90px
    
    
    if (mtmCardBody) {
      mtmCardBody.style.height = h + 'px';
      mtmCardBody.style.minHeight = '90px';
    }
    mtmChartElem.style.height = '100%';
    mtmChartElem.style.width = '100%';
  }
}

setMtmChartHeight();

const mtmChart = new Chart(mtmChartElem, {
  type: 'line',
  data: { labels, datasets },
  options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'bottom' } }, scales: { y: { ticks: { callback: v => '₹' + v } } } }
});

window.addEventListener('resize', () => {
  setMtmChartHeight();
  if (mtmChart) mtmChart.resize();
});
</script>
</body>
</html>
"""

# --- Auth routes ---
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        if request.form['username'] == USERNAME and request.form['password'] == PASSWORD:
            session['logged_in'] = True
            return redirect(url_for('index'))
        else:
            flash('Invalid credentials')
    return render_template_string(TEMPLATE_LOGIN)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# --- HTML Section routes ---
@app.route('/')
@login_required
def index():
    return render_template_string(TEMPLATE_INDEX)

@app.route('/info', methods=['GET', 'POST'])
@login_required
def show_info():
    config = load_config()
    section = 'info'
    if section not in config:
        config.add_section(section)
        save_config(config)
    data = dict(config.items(section))
    if request.method == 'POST':
        total = int(request.form['total'])
        for i in range(total):
            k = request.form.get(f'key_{i}')
            v = request.form.get(f'val_{i}')
            if k:
                config.set(section, k, v)
        save_config(config)
        flash('Saved!')
        return redirect(url_for('show_info'))
    return render_template_string(TEMPLATE_SECTION, section=section, data=data)

@app.route('/realtime', methods=['GET', 'POST'])
@login_required
def show_realtime():
    config = load_config()
    section = 'realtime'
    if section not in config:
        config.add_section(section)
        save_config(config)
    data = dict(config.items(section))
    if request.method == 'POST':
        total = int(request.form['total'])
        for i in range(total):
            k = request.form.get(f'key_{i}')
            v = request.form.get(f'val_{i}')
            if k:
                config.set(section, k, v)
        save_config(config)
        flash('Saved!')
        return redirect(url_for('show_realtime'))
    return render_template_string(TEMPLATE_SECTION, section=section, data=data)

@app.route('/users_html')
@login_required
def list_users_html():
    config = load_config()
    users = get_user_sections(config)
    return render_template_string(TEMPLATE_USERS, users=users)

@app.route('/users_html/<username>', methods=['GET', 'POST'])
@login_required
def edit_user(username):
    config = load_config()
    section = f'user-{username}'
    if section not in config:
        flash('User not found!')
        return redirect(url_for('list_users_html'))
    data = dict(config.items(section))
    if request.method == 'POST':
        total = int(request.form['total'])
        for i in range(total):
            k = request.form.get(f'key_{i}')
            v = request.form.get(f'val_{i}')
            if k:
                config.set(section, k, v)
        save_config(config)
        flash('Saved!')
        return redirect(url_for('edit_user', username=username))
    return render_template_string(TEMPLATE_EDIT_USER, username=username, data=data)

# --- JSON API endpoints (edit only) ---
@app.route('/users', methods=['GET'])
@login_required
def list_users():
    config = load_config()
    users = []
    for section in get_user_sections(config):
        users.append({
            "section": section,
            "data": dict(config.items(section))
        })
    return jsonify(users)

@app.route('/users/<username>', methods=['GET'])
@login_required
def get_user(username):
    config = load_config()
    section = f'user-{username}'
    if section not in config:
        return jsonify({"error": "User not found"}), 404
    return jsonify(dict(config.items(section)))

@app.route('/users/<username>', methods=['PUT'])
@login_required
def update_user(username):
    config = load_config()
    section = f'user-{username}'
    if section not in config:
        return jsonify({"error": "User not found"}), 404
    data = request.json
    for k, v in data.items():
        config.set(section, k, str(v))
    save_config(config)
    return jsonify({"message": "User updated"})

@app.route('/info', methods=['GET'])
@login_required
def get_info_json():
    config = load_config()
    if 'info' not in config:
        return jsonify({"error": "info section not found"}), 404
    return jsonify(dict(config.items('info')))

@app.route('/info', methods=['PUT'])
@login_required
def update_info_json():
    config = load_config()
    if 'info' not in config:
        config.add_section('info')
    data = request.json
    for k, v in data.items():
        config.set('info', k, str(v))
    save_config(config)
    return jsonify({"message": "info section updated"})

@app.route('/realtime', methods=['GET'])
@login_required
def get_realtime_json():
    config = load_config()
    if 'realtime' not in config:
        return jsonify({"error": "realtime section not found"}), 404
    return jsonify(dict(config.items('realtime')))

@app.route('/realtime', methods=['PUT'])
@login_required
def update_realtime_json():
    config = load_config()
    if 'realtime' not in config:
        config.add_section('realtime')
    data = request.json
    for k, v in data.items():
        config.set('realtime', k, str(v))
    save_config(config)
    return jsonify({"message": "realtime section updated"})

@app.route('/show_log')
@login_required
def show_log():
    log_files = sorted(glob.glob(os.path.join(LOG_DIR, "*.log")), key=os.path.getmtime, reverse=True)
    log_content = ""
    log_file_name = ""
    if log_files:
        log_file_name = os.path.basename(log_files[0])
        try:
            with open(log_files[0], "r", encoding="utf-8", errors="ignore") as f:
                log_content = f.read()[-50000:]  # Show last 50,000 chars for performance
        except Exception as e:
            log_content = f"Error reading log file: {e}"
    else:
        log_content = "No log files found."

    return render_template_string("""
    <!doctype html>
    <html lang="en">
    <head>
      <title>Latest Log File</title>
      <meta http-equiv="refresh" content="60">
      <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
      <style>
        pre { background: #f8f9fa; padding: 1em; border-radius: 5px; max-height: 70vh; overflow-y: auto; }
      </style>
    </head>
    <body class="bg-light">
    <div class="container mt-4">
      <h2>Latest Log File: {{ log_file_name }}</h2>
      <a href="{{ url_for('index') }}" class="btn btn-secondary mb-3">Back</a>
      <pre>{{ log_content }}</pre>
    </div>
    </body>
    </html>
    """, log_content=log_content, log_file_name=log_file_name)

@app.route('/download_log')
@login_required
def download_log():
    log_files = sorted(glob.glob(os.path.join(LOG_DIR, "*.log")), key=os.path.getmtime, reverse=True)
    if log_files:
        log_file_path = log_files[0]
        return send_file(log_file_path, as_attachment=True)
    else:
        flash("No log files found.")
        return redirect(url_for('index'))


@app.route('/dashboard')
@login_required
def dashboard():
    data = parse_dashboard_data()
    return render_template_string(TEMPLATE_DASHBOARD, data=data)


@app.route('/dashboard_data')
@login_required
def dashboard_data():
    return jsonify(parse_dashboard_data())

# --- Add route to rerun the program ---
@app.route('/rerun_program', methods=['POST'])
@login_required
def rerun_program():
    try:
        # Rename the existing log file to avoid overwriting
        log_files = sorted(glob.glob(os.path.join(LOG_DIR, "*.log")), key=os.path.getmtime, reverse=True)
        if log_files:
            latest_log_file = log_files[0]
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            new_log_file_name = f"kite_options_sell_{timestamp}.log"
            new_log_file_path = os.path.join(LOG_DIR, new_log_file_name)
            os.rename(latest_log_file, new_log_file_path)
            flash(f"Renamed existing log file to {new_log_file_name}")


        # The command to run
        cmd = "/bin/bash -c 'cd /home/ubuntu/env_kite/scripts && source /home/ubuntu/env_kite/bin/activate && python3 kite_options_sell.py >> /home/ubuntu/env_kite/job_log 2>&1 &'"
        # Run the command in the background
        subprocess.Popen(cmd, shell=True)
        flash("Rerun command executed. Check job_log for output.")
    except Exception as e:
        flash(f"Failed to rerun program: {e}")
    return redirect(url_for('index'))

def indian_currency(value):
    if value is None:
        return "0"

    sign = "-" if value < 0 else ""
    value = abs(round(value))

    s = str(value)
    if len(s) <= 3:
        return sign + s

    last3 = s[-3:]
    rest = s[:-3]

    result = []
    while len(rest) > 2:
        result.insert(0, rest[-2:])
        rest = rest[:-2]

    if rest:
        result.insert(0, rest)

    return sign + ",".join(result + [last3])


app.jinja_env.filters["currency"] = indian_currency

if __name__ == '__main__':
    # app.run(debug=True)

    app.run(host='0.0.0.0', port=5000, debug=True)
    # For production uncomment the below line and comment the above line, set debug=False and use_reloader=False
    # app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)
