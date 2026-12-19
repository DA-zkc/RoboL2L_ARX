"""Select an installed X5 station without opening any device on import."""
STATION_BACKENDS = ('arx_x5_2023', 'arx_x5_2023_dual')


def make_station_adapter(station, backend, *, allow_connection=False, allow_motion=False):
    if backend == 'arx_x5_2023_dual':
        from robol2l_deploy.platforms.arx.adapters.arx_dual import DualARXStation
        adapter = DualARXStation
    elif backend == 'arx_x5_2023':
        from robol2l_deploy.platforms.arx.adapters.arx import ARXStationAdapter
        adapter = ARXStationAdapter
    else:
        raise ValueError('unknown_robot_backend: ' + str(backend))
    if (allow_connection or allow_motion) and backend == 'arx_x5_2023_dual':
        raise ValueError('arx_physical_session_requires_resident_owner')
    return adapter.from_file(station, allow_connection=allow_connection, allow_motion=allow_motion)
