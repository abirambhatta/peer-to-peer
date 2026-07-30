"""Script to easily start the PalShare server."""

import os
import sys
import subprocess

def main():
    print("Starting PalShare Server...")
    
    # Ensure we are in the project root
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.chdir(project_root)
    
    # Path to virtual environment python
    if os.name == "nt":
        python_exe = os.path.join(project_root, ".venv", "Scripts", "python.exe")
    else:
        python_exe = os.path.join(project_root, ".venv", "bin", "python")
        
    if not os.path.exists(python_exe):
        print(f"Error: Virtual environment not found at {python_exe}")
        print("Please run: python -m venv .venv")
        print("And then: .venv\\Scripts\\pip install -r requirements.txt")
        sys.exit(1)
        
    # Run uvicorn via the virtual environment
    cmd = [
        python_exe, "-m", "uvicorn", 
        "server.main:app", 
        "--host", "0.0.0.0", 
        "--port", "8000"
    ]
    
    try:
        subprocess.run(cmd, check=True)
    except KeyboardInterrupt:
        print("\nServer stopped.")
    except Exception as e:
        print(f"Error starting server: {e}")

if __name__ == "__main__":
    main()
