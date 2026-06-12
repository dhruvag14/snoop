import subprocess
import os
import sys
import time

def main():
    print("Starting AI Behavioral Surveillance System & Live Dashboard...")

    # Start FastAPI backend
    backend_cmd = [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8000"]
    print(f"Running backend: {' '.join(backend_cmd)}")
    backend_process = subprocess.Popen(backend_cmd, cwd=os.path.join(os.getcwd(), "backend"))

    # Start React frontend
    frontend_process = None
    if os.path.exists("frontend/package.json"):
        print("Starting React Frontend on http://localhost:5173 (usually)...")
        # On Windows, shell=True is often required for npm commands unless using npm.cmd
        npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
        frontend_process = subprocess.Popen([npm_cmd, "run", "dev"], cwd=os.path.join(os.getcwd(), "frontend"))
    else:
        print("Frontend directory not found, skipping React server.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nShutting down AI Behavioral Surveillance System...")
        backend_process.terminate()
        if frontend_process:
            frontend_process.terminate()
        backend_process.wait()
        if frontend_process:
            frontend_process.wait()

if __name__ == "__main__":
    main()
