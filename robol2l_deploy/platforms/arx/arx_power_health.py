"""Classify X5 undervoltage evidence without writing to the SDK or estimating supply voltage."""
import math
import re

MOTORS = tuple('joint'+str(i) for i in range(1,7))+('gripper',)
SIDES = ('left','right')
# Only accept the complete native motor fault list. A mixed reason must never be auto-cleared.
_ENTRY = re.compile(r'关节\s+(?:joint[1-6]|gripper)\s+\(CAN ID \d+\)\s+故障码 0x0*4\s+\(电压过低\)', re.I)
def uv_reason(reason):
    if not isinstance(reason, str) or not reason.startswith('电机故障:'): return False
    return all(_ENTRY.fullmatch(s.strip()) for s in reason.split(':',1)[1].split(';'))

class PowerFeedback:
    def __init__(self):
        self.last = None
        self.kind = 'unknown'

    def observe(self, robot, now, max_age):
        kind, sequence = self._read(robot, now, max_age)
        previous = self.last
        if sequence is None:
            self.last = None
            self.kind = kind
        else:
            key = (robot['owner_instance'], kind)
            if not previous or previous[0] != key:
                self.kind = 'verifying' if kind == 'retained_protection' else 'checking_clear'
                self.last = (key, sequence)
            elif all(new > old for new,old in zip(sequence,previous[1])):
                self.kind = kind
                self.last = (key, sequence)
        return self.kind

    def _read(self, r, now, max_age):
        def fresh(x):
            return type(x) in (float,int) and math.isfinite(x) and 0 <= now-x <= max_age
        arms, can = r.get('arms') or {}, r.get('can') or {}
        recognized = any(uv_reason(a.get('fault')) for a in arms.values())
        unknown = ('unverified_voltage_feedback' if recognized else 'unknown', None)
        if (not r.get('owner_instance') or set(arms)!=set(SIDES) or set(can)!=set(SIDES) or
            any(c.get('up') is not True for c in can.values()) or not fresh(r.get('checked_at_s')) or
            r.get('stale') or r.get('client_lost')): return unknown
        seq=[]; retained=False; active=False
        for side in SIDES:
            a=arms[side]; ms=a.get('motors') or {}
            if (a.get('stale') is not False or not fresh(a.get('checked_at_s')) or
                a.get('offline')!=[] or a.get('gripper_offline') or a.get('overlimit') or
                set(ms)!=set(MOTORS)): return unknown
            if a.get('fault'):
                if a.get('mode')!='PROTECT' or not uv_reason(a['fault']): return unknown
                retained=True
            elif not (a.get('available') is True and a.get('holding') is True and a.get('mode')=='JOINT'):
                return unknown
            for name in MOTORS:
                m=ms[name]
                if type(m.get('error'))!=int or not fresh(m.get('feedback_s')): return unknown
                if m['error']==4 and m.get('error_name')=='电压过低': active=True
                elif m['error']!=0: return unknown
                seq.append(m['feedback_s'])
        if active: return 'active_undervoltage', None
        if bool(r.get('native_fault')) != retained: return unknown
        return ('retained_protection' if retained else 'clear'),tuple(seq)
