"""Script to easily start the PalShare client."""

import os
import sys
import subprocess

def main():
    print("Starting PalShare Client...")
    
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
        
    # Add project root to PYTHONPATH so absolute imports work
    env = os.environ.copy()
    env["PYTHONPATH"] = project_root
        
    # Run the client
    cmd = [python_exe, "client/main.py"]
    
    try:
        subprocess.run(cmd, env=env, check=True)
    except KeyboardInterrupt:
        print("\nClient stopped.")
    except Exception as e:
        print(f"Error starting client: {e}")

if __name__ == "__main__":
    main()
