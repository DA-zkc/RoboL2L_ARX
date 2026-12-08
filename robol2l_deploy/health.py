"""Read-only device health. Native faults and missing telemetry stay distinct."""
import math
import time
import threading
import copy
from collections import deque


def number(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError): return None


def arm_health(unit):
    arm = getattr(unit.driver, '_arm', None)
    if arm is None:
        return dict(state='not_connected', available=False, holding=False, motors={})
    status = arm.get_status()
    fault = status.get('fault') or getattr(arm, 'fault', None)
    offline = status.get('offline') or getattr(arm, 'offline_joints', None) or []
    mode = status.get('mode', 'UNKNOWN')
    motors = {}
    controller = getattr(arm, '_ctrl', None)
    if controller is not None:
        objects = list(getattr(controller, 'motors', []))
        if getattr(controller, 'gripper', None) is not None: objects.append(controller.gripper)
        for i, motor in enumerate(objects):
            fb = motor.feedback
            code = getattr(fb, 'error', None)
            motors['joint'+str(i+1) if i < 6 else 'gripper'] = dict(
                motor_id=motor.motor_id, error=code,
                error_name=motor.decode_error(code) if code is not None else None,
                temperature=number(getattr(fb, 'temperature', None)),
                temp_rotor=number(getattr(fb, 'temp_rotor', None)),
                current_A=number(getattr(fb, 'current', None)),
                torque_Nm=number(getattr(fb, 'torque', None)),
                feedback_s=number(getattr(fb, 'ts', None)))
    bad = bool(fault or offline or status.get('gripper_offline') or status.get('overlimit') or
               any(m['error'] for m in motors.values()))
    return dict(state='fault' if bad else 'ready' if mode == 'JOINT' else 'idle',
                available=not bad, holding=not bad and mode == 'JOINT',
                holding_verified=False, mode=mode, fault=str(fault) if fault else None,
                offline=list(offline), gripper_offline=bool(status.get("gripper_offline")),
                overlimit=bool(status.get("overlimit")), motors=motors, checked_at_s=time.time())


def station_health(station):
    arms = {}
    for side, unit in station.arms.items():
        try: arms[side] = arm_health(unit)
        except Exception as error:
            arms[side] = dict(state='unknown', available=False, holding=False,
                              error=str(error), checked_at_s=time.time(), motors={})
    return dict(version=1, checked_at_s=time.time(), arms=arms,
                native_fault=any(a['state']=='fault' for a in arms.values()),
                available=all(a['available'] for a in arms.values()))


class HealthSampler:
    """One bounded-count reader per arm; a stuck SDK read cannot hide its peer."""
    def __init__(self, station, stop, stale_s):
        self.station, self.stop, self.stale_s = station, stop, stale_s
        self.rows, self.threads = {}, []
        for side, unit in station.arms.items():
            def sample(side=side, unit=unit):
                while not stop.is_set():
                    try: value = arm_health(unit)
                    except Exception as error:
                        value = dict(state='unknown',available=False,holding=False,error=str(error),motors={})
                    self.rows[side] = dict(value, checked_at_s=time.time())
                    stop.wait(.5)
            thread=threading.Thread(target=sample,daemon=True,name='health-'+side)
            thread.start();self.threads.append(thread)

    def snapshot(self):
        now=time.time();arms={}
        for side in self.station.arms:
            row=copy.deepcopy(self.rows.get(side,dict(state='unknown',available=False,holding=False,motors={})))
            stamp=row.get('checked_at_s')
            row['stale'] = stamp is None or now-stamp > self.stale_s
            if row['stale']:
                row.update(state='unknown',available=False,holding=False,error='native_health_read_stale')
            arms[side]=row
        return dict(version=1,checked_at_s=now,arms=arms,
                    native_fault=any(a['state']=='fault' or a.get('fault') for a in arms.values()),
                    available=all(a['available'] for a in arms.values()))


class ThermalHistory:
    """Display trends, without inventing a motor-temperature safety limit."""
    def __init__(self, policy=None):
        self.samples = deque(maxlen=240)
        self.policy = dict(policy or {})
        if self.policy:
            warning, critical = number(self.policy.get('warning_c')), number(self.policy.get('critical_c'))
            if warning is None or critical is None or not 0 < warning < critical or self.policy.get('field') != 'temperature':
                raise ValueError('invalid_thermal_warning_configuration')

    def annotate(self, health):
        now = health['checked_at_s']
        values = {(side, name): motor.get('temperature')
                  for side, arm in health['arms'].items()
                  for name, motor in arm.get('motors', {}).items()}
        self.samples.append((now, values))
        alerts = []
        baseline = next(((stamp, row) for stamp, row in reversed(self.samples)
                         if now-stamp >= 60.), None)
        for side, arm in health['arms'].items():
            for name, motor in arm.get('motors', {}).items():
                old = baseline[1].get((side, name)) if baseline else None
                new = motor.get('temperature')
                motor['temperature_change_60s'] = None if old is None or new is None else new-old
                motor['trend_window_s'] = None if not baseline else now-baseline[0]
                level = ('critical' if new >= self.policy['critical_c'] else
                         'warning' if new >= self.policy['warning_c'] else 'normal') if new is not None and self.policy else 'unconfigured'
                motor['thermal_level'] = level
                if level in ('warning','critical'):
                    alerts.append(dict(arm=side,motor=name,temperature=new,level=level))
        health['thermal_policy'] = dict(automatic_protection_configured=False,
            early_warning_configured=bool(self.policy), configuration=self.policy,
            reason='verified_parking_route_required', native_protection_retained=True)
        health['thermal_alerts'] = alerts
        return health
