from fastapi import FastAPI, BackgroundTasks
from pydantic import BaseModel
import subprocess
import os
import time
from dotenv import load_dotenv
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

load_dotenv()

app = FastAPI()

app.mount("/static", StaticFiles(directory="frontend"), name="static")

@app.get("/")
def serve_frontend():
    return FileResponse("frontend/index.html")
    
REPO_PATH = os.getenv("TARGET_REPO_PATH")

deploy_state = {
    "status": "idle",
    "branch": None,
    "remote": None,
    "step": None,
    "started_at": None,
    "finished_at": None,
}


class DeployRequest(BaseModel):
    branch: str
    remote: str = "origin"


def run_command(args: list[str]) -> dict:
    result = subprocess.run(
        args,
        capture_output=True,
        text=True,
        cwd=REPO_PATH,
        env=os.environ.copy()
    )
    return {
        "stdout": result.stdout.strip(),
        "stderr": result.stderr.strip(),
        "returncode": result.returncode
    }


def run_step(args: list[str]) -> bool:
    label = ' '.join(args)
    print(f"[deploy] running: {label}")
    start = time.time()

    deploy_state["step"] = label

    result = run_command(args)
    elapsed = round(time.time() - start, 1)

    if result["stdout"]:
        print(f"[deploy] stdout: {result['stdout']}")
    if result["stderr"]:
        print(f"[deploy] stderr: {result['stderr']}")

    if result["returncode"] != 0:
        print(f"[deploy] FAILED at: {label} ({elapsed}s)")
        return False

    print(f"[deploy] done: {label} ({elapsed}s)")
    return True


def run_build_streaming() -> bool:
    print(f"[deploy] running: docker compose up -d --build")
    start = time.time()

    deploy_state["step"] = "docker compose up -d --build"

    process = subprocess.Popen(
        ["docker", "compose", "up", "-d", "--build"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=REPO_PATH,
        env=os.environ.copy()
    )

    for line in process.stdout:
        print(f"[build] {line}", end="")

    process.wait()
    elapsed = round(time.time() - start, 1)

    if process.returncode != 0:
        print(f"[deploy] FAILED at: docker compose up -d --build ({elapsed}s)")
        return False

    print(f"[deploy] done: docker compose up -d --build ({elapsed}s)")
    return True


def run_deploy(branch: str, remote: str):
    global deploy_state

    deploy_state["status"] = "deploying"
    deploy_state["branch"] = branch
    deploy_state["remote"] = remote
    deploy_state["step"] = None
    deploy_state["started_at"] = time.time()
    deploy_state["finished_at"] = None

    total_start = time.time()
    print(f"[deploy] ═══ starting: {remote}/{branch} ═══")

    for step in [
        ["git", "fetch", "--all"],
        ["git", "checkout", branch],
        ["git", "reset", "--hard", f"{remote}/{branch}"],
        ["docker", "compose", "down", "--volumes", "--remove-orphans"],
    ]:
        if not run_step(step):
            deploy_state["status"] = "failed"
            deploy_state["finished_at"] = time.time()
            return

    if not run_build_streaming():
        deploy_state["status"] = "failed"
        deploy_state["finished_at"] = time.time()
        return

    total = round(time.time() - total_start, 1)
    print(f"[deploy] ═══ done: {remote}/{branch} is live. total: {total}s ═══")

    deploy_state["status"] = "done"
    deploy_state["finished_at"] = time.time()


@app.post("/api/deploy")
def deploy(request: DeployRequest, background_tasks: BackgroundTasks):
    if deploy_state["status"] == "deploying":
        return {"success": False, "error": "a deploy is already in progress"}

    background_tasks.add_task(run_deploy, request.branch, request.remote)
    return {"success": True, "task": "initiated"}


@app.get("/api/deploy-status")
def get_deploy_status():
    elapsed = None
    if deploy_state["started_at"]:
        end = deploy_state["finished_at"] or time.time()
        elapsed = round(end - deploy_state["started_at"], 1)

    return {
        "status": deploy_state["status"],
        "branch": deploy_state["branch"],
        "remote": deploy_state["remote"],
        "step": deploy_state["step"],
        "elapsed_seconds": elapsed
    }


@app.get("/api/state")
def get_state():
    branch_result = run_command(["git", "branch", "--show-current"])

    if branch_result["returncode"] != 0:
        return {"error": "could not read git branch", "detail": branch_result["stderr"]}

    ps_result = run_command(["docker", "compose", "ps", "--quiet"])

    containers_running = (
        ps_result["returncode"] == 0 and
        len(ps_result["stdout"]) > 0
    )

    return {
        "current_branch": branch_result["stdout"],
        "containers_running": containers_running
    }


@app.get("/api/branches")
def get_branches():
    result = run_command(["git", "branch", "-r"])

    if result["returncode"] != 0:
        return {"error": "could not read branches", "detail": result["stderr"]}

    raw_lines = result["stdout"].splitlines()

    branches = []
    for line in raw_lines:
        cleaned = line.strip()
        if "HEAD" in cleaned:
            continue
        branches.append(cleaned)

    return {"branches": branches}


@app.get("/api/services")
def get_services():
    result = run_command(["docker", "compose", "ps", "--services"])

    if result["returncode"] != 0:
        return {"error": "could not fetch services", "detail": result["stderr"]}

    services = [s for s in result["stdout"].splitlines() if s.strip()]

    return {"services": services}


@app.get("/api/logs")
def get_logs(service: str):
    result = run_command(
        ["docker", "compose", "logs", "--tail=150", "--no-log-prefix", service]
    )

    if result["returncode"] != 0:
        return {"error": "could not fetch logs", "detail": result["stderr"]}

    return {
        "service": service,
        "logs": result["stdout"]
    }