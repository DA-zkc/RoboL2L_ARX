"""One explicitly authorized physical experiment; no automatic restart/resume."""
import argparse
from pathlib import Path
import threading
from uuid import uuid4
from experiment_player.core import Console
from experiment_player.server import Server,handler
from robol2l_deploy.platforms.arx.adapters.arx_dual import DualARXStation
from robol2l_deploy.common.files import ROOT, read_json
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler
from robol2l_deploy.physical import authorize, revoke
from robol2l_deploy.cap.official_agent import CodexPlanAgent
from robol2l_deploy.cap.session import CapController
from robol2l_deploy.cap.physical_task import DualJointTask


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize-physical-task',action='store_true',required=True)
    parser.add_argument('--authorization',required=True)
    parser.add_argument('--station',default='.robol2l/workcell/active.json')
    parser.add_argument('--robot-backend',choices=('arx_x5_2023_dual',),default='arx_x5_2023_dual')
    parser.add_argument('--codex-model',required=True)
    parser.add_argument('--codex-bin',default='codex')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--output',default='.robol2l/physical-cap')
    parser.add_argument('--task',choices=('joint',),required=True)
    parser.add_argument('--goal', help='Natural-language goal for the dual-arm joint task')
    args=parser.parse_args()
    if not (args.goal or '').strip():
        parser.error('--task joint requires the dual ARX backend and a nonempty --goal')
    if not args.authorization.strip():
        parser.error('--authorization requires a nonempty description')
    from robol2l_deploy.platforms.arx.workcell import verify, require_links
    from robol2l_deploy.platforms.arx.arx_owner import ensure_owner
    station_path = Path(args.station).resolve()
    cfg = read_json(station_path)
    verify(cfg, station_path.parent)
    if cfg.get('phase') != 'active':
        parser.error('An accepted active dual-arm workcell is required')
    require_links(cfg)
    owner_socket = ensure_owner(station_path, ROOT/'.robol2l/arx-owner')
    adapter = DualARXStation.from_file(station_path, allow_connection=True, owner_socket=owner_socket)
    root=Path(args.output)/uuid4().hex;root.mkdir(parents=True)
    runtime=StationRuntime(adapter,root/'hardware')
    console=Console(root/'console');cap=CapController(runtime)
    server=Server(('127.0.0.1',args.port),hardware_handler(handler(console),runtime,cap_controller=cap))
    try:
        # Acquire the installed station observation before enabling the session.
        runtime.get_observation()
        model=CodexPlanAgent(args.codex_model,executable=args.codex_bin)
        task = DualJointTask(args.goal)
        authorize(runtime,task.context.task_name,args.authorization,
            probe_distance_m=.004,require_probe=False)
        cap.start(model,task)
        def disable_after_session():
            cap.thread.join();revoke(runtime)
        threading.Thread(target=disable_after_session,daemon=True).start()
        print('Physical CaP session ('+args.robot_backend+'): '+str(root.resolve()),flush=True)
        print('Workbench: http://127.0.0.1:'+str(args.port)+'/hardware',flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        cap.pause()
        if cap.thread:cap.thread.join()
    finally:
        revoke(runtime);server.server_close();runtime.close();console.shutdown()


if __name__=='__main__':main()
