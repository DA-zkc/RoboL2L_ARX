"""Platform-specific console and hardware composition."""
import argparse
import importlib
import os
from pathlib import Path
from robol2l_deploy.common.files import ROOT
from experiment_player.core import Console
from experiment_player.server import Server, handler

def main():
    from robol2l_deploy.adapters import STATION_BACKENDS, make_station_adapter

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", default=".robol2l")
    parser.add_argument('--hardware-station', help='Opt-in station for the modular hardware workbench')
    parser.add_argument('--robot-backend', choices=STATION_BACKENDS, default='arx_x5_2023_dual', help='Select one library before the physical experiment')
    parser.add_argument('--hardware-mock', action='store_true', help='Synthetic hardware workbench; no device access')
    parser.add_argument('--hardware-connect', action='store_true', help='Permit opening the installed SDK for sensing; ARX initialization can energize both arms')
    parser.add_argument('--hardware-motion', action='store_true', help='Explicitly enable the installed hardware Runtime motion gate')
    args = parser.parse_args()
    if args.hardware_station and args.hardware_mock:
        parser.error('Choose physical or mock hardware')
    if args.hardware_connect and not args.hardware_station:
        parser.error('Hardware connection requires an explicit station')
    if args.hardware_motion and not (args.hardware_station or args.hardware_mock):
        parser.error('Motion requires a station or an explicit synthetic workbench')
    factory = None
    model_settings=None
    if os.environ.get('ROBOL2L_MANAGED_SESSION'):
        model_settings=Path(args.data_dir).resolve().parent.parent/'model-settings.json'
    console = Console(args.data_dir, factory,model_settings_path=model_settings)
    selected_handler = handler(console)
    hardware = None
    if args.hardware_station or args.hardware_mock:
        from robol2l_deploy.runtime import StationRuntime
        from robol2l_deploy.web import hardware_handler
        if args.hardware_mock:
            from robol2l_deploy.adapters.mock import MockAdapter
            adapter = MockAdapter(6)
        else:
            if args.robot_backend == 'arx_x5_2023_dual' and (args.hardware_connect or args.hardware_motion):
                from robol2l_deploy.platforms.arx.arx_owner import ensure_owner
                from robol2l_deploy.platforms.arx.adapters.arx_dual import DualARXStation
                owner_socket = ensure_owner(args.hardware_station, ROOT/'.robol2l/arx-owner')
                adapter = DualARXStation.from_file(args.hardware_station, allow_connection=True,
                    allow_motion=False, owner_socket=owner_socket)
                if args.hardware_motion:
                    adapter.allow_motion = True
            else:
                adapter = make_station_adapter(args.hardware_station, args.robot_backend,
                    allow_connection=args.hardware_connect or args.hardware_motion, allow_motion=args.hardware_motion)
        hardware = StationRuntime(adapter, Path(args.data_dir)/'hardware', allow_motion=args.hardware_motion)
        selected_handler = hardware_handler(selected_handler, hardware, model_config=lambda: console.snapshot()["config"],
            experiment_root=model_settings.parent if model_settings else Path(args.data_dir))
    server = Server(("127.0.0.1", args.port), selected_handler)
    print(f"RoboL2L ARX Console: http://127.0.0.1:{args.port} | hardware={'configured (motion disabled)' if args.hardware_station and not args.hardware_motion else 'mock' if args.hardware_mock else 'configured' if factory or hardware else 'not connected'}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        console.shutdown()
        if hardware is not None:
            hardware.close()
