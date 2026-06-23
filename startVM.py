import urllib.request
import oci
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse


app = FastAPI()

# INSTANCE_ID = "ocid1.instance.oc1.ap-mumbai-1.anrg6ljrm7hai7ac6fqoxa3eeghdw3dskz6hshfreulm6wmcll3mspws2ygq"

INSTANCE_ID = None  # Will be set dynamically from OCI config file

# Change this if your algo dashboard runs on a different port
DASHBOARD_PORT = 5000

# Change this if your dashboard has a specific route/path
DASHBOARD_PATH = "/login"


def get_clients():
    global INSTANCE_ID
    config = oci.config.from_file()
    compute_client = oci.core.ComputeClient(config)
    network_client = oci.core.VirtualNetworkClient(config)
    INSTANCE_ID = config['instance_id']
    return compute_client, network_client, INSTANCE_ID


def get_instance_details():
    compute_client, network_client, INSTANCE_ID = get_clients()

    instance = compute_client.get_instance(INSTANCE_ID).data

    public_ip = None

    vnic_attachments = compute_client.list_vnic_attachments(
        compartment_id=instance.compartment_id,
        instance_id=INSTANCE_ID
    ).data

    for attachment in vnic_attachments:
        if attachment.lifecycle_state == "ATTACHED":
            vnic = network_client.get_vnic(attachment.vnic_id).data
            public_ip = vnic.public_ip
            break

    dashboard_url = None
    if public_ip:
        dashboard_url = f"http://{public_ip}:{DASHBOARD_PORT}{DASHBOARD_PATH}"

    return {
        "display_name": instance.display_name,
        "lifecycle_state": instance.lifecycle_state,
        "availability_domain": instance.availability_domain,
        "public_ip": public_ip,
        "dashboard_url": dashboard_url
    }


def is_dashboard_available(url):
    if not url:
        return False

    try:
        urllib.request.urlopen(url, timeout=3)
        return True
    except Exception:
        return False


@app.get("/", response_class=HTMLResponse)
def home():
    return """
<!DOCTYPE html>
<html>
<head>
    <title>OCI VM Local Controller</title>
    <style>
        body {
            margin: 0;
            font-family: Arial, sans-serif;
            background: #0f172a;
            color: #e5e7eb;
        }

        .container {
            max-width: 850px;
            margin: 50px auto;
            padding: 30px;
        }

        .card {
            background: #111827;
            border: 1px solid #374151;
            border-radius: 16px;
            padding: 28px;
            box-shadow: 0 10px 25px rgba(0,0,0,0.35);
        }

        h1 {
            margin-top: 0;
            font-size: 30px;
            color: #f9fafb;
        }

        .status-box {
            margin-top: 20px;
            padding: 22px;
            border-radius: 14px;
            background: #1f2937;
            border-left: 8px solid #6b7280;
        }

        .status-running {
            border-left-color: #22c55e;
        }

        .status-stopped {
            border-left-color: #ef4444;
        }

        .status-starting {
            border-left-color: #f59e0b;
        }

        .status-text {
            font-size: 32px;
            font-weight: bold;
            margin-bottom: 8px;
        }

        .info-row {
            margin: 8px 0;
            color: #d1d5db;
            font-size: 15px;
        }

        .label {
            color: #9ca3af;
            display: inline-block;
            width: 150px;
        }

        button {
            border: none;
            padding: 14px 22px;
            margin: 18px 8px 0 0;
            border-radius: 10px;
            font-size: 16px;
            cursor: pointer;
            font-weight: bold;
        }

        .btn-refresh {
            background: #2563eb;
            color: white;
        }

        .btn-start {
            background: #16a34a;
            color: white;
        }

        .btn-shutdown {
            background: #dc2626;
            color: white;
        }

        .btn-open {
            background: #f59e0b;
            color: #111827;
        }

        .btn-disabled {
            background: #4b5563;
            color: #9ca3af;
            cursor: not-allowed;
        }

        #message {
            margin-top: 22px;
            padding: 16px;
            background: #020617;
            border-radius: 10px;
            color: #cbd5e1;
            white-space: pre-wrap;
            min-height: 45px;
        }

        .small {
            margin-top: 18px;
            font-size: 13px;
            color: #9ca3af;
        }

        a {
            color: #38bdf8;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="card">
            <h1>OCI Algo VM Controller</h1>

            <div id="statusBox" class="status-box">
                <div id="statusText" class="status-text">Checking...</div>
                <div class="info-row"><span class="label">VM Name:</span><span id="vmName">-</span></div>
                <div class="info-row"><span class="label">Public IP:</span><span id="publicIp">-</span></div>
                <div class="info-row"><span class="label">Dashboard URL:</span><span id="dashboardUrl">-</span></div>
                <div class="info-row"><span class="label">Last Updated:</span><span id="lastUpdated">-</span></div>
            </div>

            <button class="btn-refresh" onclick="refreshStatus()">Refresh Status</button>
            <button id="startBtn" class="btn-start" onclick="startVM()">Start VM</button>
            <button id="shutdownBtn" class="btn-shutdown" onclick="shutdownVM()">Shutdown VM</button>
            <button id="openBtn" class="btn-open" onclick="openDashboard()">Open Algo Dashboard</button>

            <div id="message">Ready.</div>

            <div class="small">
                This dashboard runs locally on your laptop at http://127.0.0.1:9000.
            </div>
        </div>
    </div>

<script>
    let currentDashboardUrl = null;

    function setMessage(msg) {
        document.getElementById("message").innerText = msg;
    }

    function setStatusBox(state) {
        const box = document.getElementById("statusBox");
        box.className = "status-box";

        if (state === "RUNNING") {
            box.classList.add("status-running");
        } else if (state === "STOPPED") {
            box.classList.add("status-stopped");
        } else if (state === "STARTING" || state === "STOPPING") {
            box.classList.add("status-starting");
        }
    }

    async function refreshStatus() {
        try {
            setMessage("Checking VM status...");

            const response = await fetch("/api/status");
            const data = await response.json();

            if (data.status === "error") {
                setMessage("Error: " + data.message);
                return;
            }

            const vm = data.vm;
            const state = vm.lifecycle_state;

            currentDashboardUrl = vm.dashboard_url;

            document.getElementById("statusText").innerText = state;
            document.getElementById("vmName").innerText = vm.display_name || "-";
            document.getElementById("publicIp").innerText = vm.public_ip || "-";

            if (vm.dashboard_url) {
                document.getElementById("dashboardUrl").innerHTML =
                    `<a href="${vm.dashboard_url}" target="_blank">${vm.dashboard_url}</a>`;
            } else {
                document.getElementById("dashboardUrl").innerText = "-";
            }

            document.getElementById("lastUpdated").innerText = new Date().toLocaleString();

            setStatusBox(state);

            const startBtn = document.getElementById("startBtn");
            const shutdownBtn = document.getElementById("shutdownBtn");
            const openBtn = document.getElementById("openBtn");

            if (state === "RUNNING") {
                startBtn.disabled = true;
                startBtn.className = "btn-disabled";
                startBtn.innerText = "VM Already Running";

                shutdownBtn.disabled = false;
                shutdownBtn.className = "btn-shutdown";
                shutdownBtn.innerText = "Shutdown VM";

                openBtn.disabled = false;
                openBtn.className = "btn-open";

            } else if (state === "STARTING") {
                startBtn.disabled = true;
                startBtn.className = "btn-disabled";
                startBtn.innerText = "VM Starting...";

                shutdownBtn.disabled = true;
                shutdownBtn.className = "btn-disabled";
                shutdownBtn.innerText = "Shutdown VM";

                openBtn.disabled = true;
                openBtn.className = "btn-disabled";

            } else if (state === "STOPPING") {
                startBtn.disabled = true;
                startBtn.className = "btn-disabled";
                startBtn.innerText = "VM Stopping...";

                shutdownBtn.disabled = true;
                shutdownBtn.className = "btn-disabled";
                shutdownBtn.innerText = "VM Stopping...";

                openBtn.disabled = true;
                openBtn.className = "btn-disabled";

            } else if (state === "STOPPED") {
                startBtn.disabled = false;
                startBtn.className = "btn-start";
                startBtn.innerText = "Start VM";

                shutdownBtn.disabled = true;
                shutdownBtn.className = "btn-disabled";
                shutdownBtn.innerText = "VM Already Stopped";

                openBtn.disabled = true;
                openBtn.className = "btn-disabled";

            } else {
                startBtn.disabled = false;
                startBtn.className = "btn-start";
                startBtn.innerText = "Start VM";

                shutdownBtn.disabled = true;
                shutdownBtn.className = "btn-disabled";
                shutdownBtn.innerText = "Shutdown VM";

                openBtn.disabled = true;
                openBtn.className = "btn-disabled";
            }

            let dashboardMsg = "";
            if (data.dashboard_available) {
                dashboardMsg = "\\nDashboard is reachable.";
            } else if (state === "RUNNING") {
                dashboardMsg = "\\nVM is running, but dashboard is not reachable yet.";
            }

            setMessage("Status refreshed successfully." + dashboardMsg);

        } catch (error) {
            setMessage("Error while checking status: " + error);
        }
    }

    async function startVM() {
        try {
            setMessage("Sending start request to OCI...");

            const response = await fetch("/api/start", {
                method: "POST"
            });

            const data = await response.json();

            if (data.status === "error") {
                setMessage("Error: " + data.message);
                return;
            }

            setMessage(data.message + "\\nRefreshing status every 10 seconds...");

            await refreshStatus();

            let attempts = 0;
            const poller = setInterval(async () => {
                attempts += 1;
                await refreshStatus();

                const state = document.getElementById("statusText").innerText;

                if (state === "RUNNING" || attempts >= 30) {
                    clearInterval(poller);

                    if (state === "RUNNING") {
                        setMessage("VM is running. You can now open the algo dashboard.");
                    } else {
                        setMessage("VM start request was sent, but VM is taking longer than expected. Please refresh status.");
                    }
                }
            }, 10000);

        } catch (error) {
            setMessage("Error while starting VM: " + error);
        }
    }

    async function shutdownVM() {
        try {
            const confirmShutdown = confirm("Are you sure you want to shutdown the OCI VM?");

            if (!confirmShutdown) {
                setMessage("Shutdown cancelled.");
                return;
            }

            setMessage("Sending shutdown request to OCI...");

            const response = await fetch("/api/shutdown", {
                method: "POST"
            });

            const data = await response.json();

            if (data.status === "error") {
                setMessage("Error: " + data.message);
                return;
            }

            setMessage(data.message + "\\nRefreshing status every 10 seconds...");

            await refreshStatus();

            let attempts = 0;
            const poller = setInterval(async () => {
                attempts += 1;
                await refreshStatus();

                const state = document.getElementById("statusText").innerText;

                if (state === "STOPPED" || attempts >= 30) {
                    clearInterval(poller);

                    if (state === "STOPPED") {
                        setMessage("VM is stopped successfully.");
                    } else {
                        setMessage("Shutdown request was sent, but VM is taking longer than expected. Please refresh status.");
                    }
                }
            }, 10000);

        } catch (error) {
            setMessage("Error while shutting down VM: " + error);
        }
    }

    function openDashboard() {
        if (currentDashboardUrl) {
            window.open(currentDashboardUrl, "_blank");
        } else {
            setMessage("Dashboard URL not available. Refresh status first.");
        }
    }

    refreshStatus();

    setInterval(refreshStatus, 30000);
</script>
</body>
</html>
    """


@app.get("/api/status")
def api_status():
    try:
        vm = get_instance_details()
        dashboard_available = False

        if vm["lifecycle_state"] == "RUNNING" and vm["dashboard_url"]:
            dashboard_available = is_dashboard_available(vm["dashboard_url"])

        return JSONResponse({
            "status": "success",
            "vm": vm,
            "dashboard_available": dashboard_available
        })

    except Exception as e:
        return JSONResponse({
            "status": "error",
            "message": str(e)
        })


@app.post("/api/start")
def api_start():
    try:
        compute_client, network_client = get_clients()
        instance = compute_client.get_instance(INSTANCE_ID).data

        current_state = instance.lifecycle_state

        if current_state == "RUNNING":
            return JSONResponse({
                "status": "success",
                "message": "VM is already running.",
                "previous_state": current_state
            })

        if current_state == "STARTING":
            return JSONResponse({
                "status": "success",
                "message": "VM is already starting.",
                "previous_state": current_state
            })

        if current_state == "STOPPING":
            return JSONResponse({
                "status": "success",
                "message": "VM is stopping. Wait for it to stop completely before starting again.",
                "previous_state": current_state
            })

        response = compute_client.instance_action(INSTANCE_ID, "START")

        return JSONResponse({
            "status": "success",
            "message": "VM start request sent successfully.",
            "previous_state": current_state,
            "new_state": response.data.lifecycle_state
        })

    except Exception as e:
        return JSONResponse({
            "status": "error",
            "message": str(e)
        })


@app.post("/api/shutdown")
def api_shutdown():
    try:
        compute_client, network_client = get_clients()
        instance = compute_client.get_instance(INSTANCE_ID).data

        current_state = instance.lifecycle_state

        if current_state == "STOPPED":
            return JSONResponse({
                "status": "success",
                "message": "VM is already stopped.",
                "previous_state": current_state
            })

        if current_state == "STOPPING":
            return JSONResponse({
                "status": "success",
                "message": "VM is already stopping.",
                "previous_state": current_state
            })

        if current_state == "STARTING":
            return JSONResponse({
                "status": "success",
                "message": "VM is currently starting. Wait until it becomes RUNNING before shutting it down.",
                "previous_state": current_state
            })

        response = compute_client.instance_action(INSTANCE_ID, "SOFTSTOP")

        return JSONResponse({
            "status": "success",
            "message": "VM shutdown request sent successfully.",
            "previous_state": current_state,
            "new_state": response.data.lifecycle_state
        })

    except Exception as e:
        return JSONResponse({
            "status": "error",
            "message": str(e)
        })
    

# Run with:
#   uvicorn startVM:app --host 0.0.0.0 --port 5000
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("startVM:app", host="localhost", port=9000, reload=True)
