"""Link-loss run: vernier-bench.py with on-screen cues to switch the sensor off and back on.

usage: GOGO_SN=… C3_PORT=… python3 link-loss.py <label> <factory.bin>
Cue OFF 15 s after the first connect, cue ON 25 s later; the stream runs 130 s from the first connect.
"""
import os, subprocess, sys, threading, time

OFF_AFTER_S, ON_AFTER_S = 15, 25


def cue(text):
    subprocess.Popen(["osascript", "-e", f'display dialog "{text}" with title "Vernier link-loss test" buttons {{"OK"}} giving up after 20'])
    print(f"[cue {time.strftime('%H:%M:%S')}] {text}", flush=True)


def cues():
    time.sleep(OFF_AFTER_S)
    cue("Switch the Go Direct sensor OFF now")
    time.sleep(ON_AFTER_S)
    cue("Switch the Go Direct sensor back ON now")


env = dict(os.environ, STREAM_S="130")
bench = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vernier-bench.py")
p = subprocess.Popen([sys.executable, "-u", bench, *sys.argv[1:]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
started = False
for line in p.stdout:
    print(line, end="", flush=True)
    if not started and "connected=1" in line:
        started = True
        threading.Thread(target=cues, daemon=True).start()
p.wait()
