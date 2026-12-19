import sys,threading,time,tempfile,os
from pathlib import Path
from test_arx_dual import fixture_station
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler
from experiment_player.core import Console
from experiment_player.server import Server,handler
with tempfile.TemporaryDirectory() as td:
    arm=fixture_station()
    assert arm.synthetic
    for unit in arm.arms.values(): unit.gripper=(0.,1.)
    rt=StationRuntime(arm,Path(td)/'rt')
    def health():
        while not rt.closed:
            rt._device_health=dict(available=True,checked_at_s=time.time(),arms={s:dict(available=True,stale=False) for s in arm.arms})
            time.sleep(.1)
    threading.Thread(target=health,daemon=True).start()
    os.environ.update(ROBOL2L_LAUNCHER_URL='http://127.0.0.1:0',ROBOL2L_ARX_STUDIO='1',ROBOL2L_MANUAL_CONSOLE='1',ROBOL2L_MANAGED_SESSION='fixture')
    rt.get_robot_state()
    c=Console(Path(td)/'console')
    srv=Server(('127.0.0.1',0),hardware_handler(handler(c),rt))
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    print(srv.server_port,flush=True)
    try: sys.stdin.readline()
    finally: srv.shutdown();srv.server_close();rt.close();c.shutdown()
