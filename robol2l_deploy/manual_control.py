"""Operator hand-off inside the existing ARX Runtime. No device opens or alternate controller."""
import math
import secrets
from uuid import uuid4

from robol2l_deploy.common.contracts import Pose


def number(x):
    if type(x) not in (int,float) or not math.isfinite(x):
        raise ValueError('finite_number_required')
    return x


def fields(d, *keys):
    if not isinstance(d,dict) or set(d)!=set(keys):
        raise ValueError('invalid_manual_arguments')


class ManualControl:
    """Mutations and status run under the station handler's existing control_lock."""
    def __init__(self,rt,experiment,cap,teach,operator,enabled=False):
        self.rt,self.exp,self.cap,self.teach,self.op=rt,experiment,cap,teach,operator
        self.enabled=enabled
        self.owner=None
        self.epoch=uuid4().hex
        self.version=0
        self.plan=None
        self.receipt=None
        self.last_job=None
        self.reset_cursor=None

    def active_worker(self):
        return self.exp.busy() or bool(self.cap.thread and self.cap.thread.is_alive())

    def scope(self):
        return (self.exp.state or {}).get('session_id')

    def station_epoch(self):
        return f"{self.epoch}.{self.rt._abort_generation}"

    def ready(self, *, restoring=False):
        h=self.rt.health_snapshot()
        robot=h.get('robot') or {}
        if self.rt.closed or ((self.rt.paused or self.rt._execution_abort.is_set()) and not restoring) or self.rt.emergency_stopped or self.rt.faulted or h.get('data_fault') or h.get('recovery_requires_inspection'):
            raise ValueError('station_interlock_active')
        if robot.get('available') is not True or robot.get('stale') is not False or robot.get('client_lost') or robot.get('native_fault'):
            raise ValueError('arm_feedback_unavailable')
        for side in ('left','right'):
            arm=(robot.get('arms') or {}).get(side) or {}
            if arm.get('available') is not True or arm.get('stale') is not False or arm.get('fault'):
                raise ValueError('arm_feedback_unavailable')
        if self.active_worker() or h.get('busy') or self.teach.token:
            raise ValueError('wait_for_active_operation')

    def status(self, token=None):
        mine=bool(self.owner and token==self.owner)
        busy=self.active_worker() or self.rt.health_snapshot()['busy']
        fixed=None
        if not self.exp.active():
            try: fixed=(self.exp.fixed_initial_pose.load() or {}).get('id')
            except (ValueError,OSError,KeyError):pass
        state=self.exp.state or {}
        receipt=self.receipt
        if self.reset_cursor and self.reset_cursor[0]==self.scope() and not busy:
            result=next((v for v in reversed(state.get('interventions',[])[self.reset_cursor[1]:])
                         if v.get('kind')=='arm_return_result'),{})
            receipt=('Reset command completed · check the physical scene' if result.get('command_completed') is True
                     else 'Reset not confirmed · inspect the experiment record')
        return dict(enabled=self.enabled,epoch=self.station_epoch(),version=self.version,run=self.scope(),
            owned=bool(self.owner),mine=mine,busy=busy, fixed=fixed,
            reset='experiment' if self.exp.active() and (self.exp.state or {}).get('initial') else 'fixed' if fixed else None,
            reset_speed=state.get("reset_speed_multiplier",state.get("speed_factor",0.3)) if self.exp.active() else None,
            receipt=receipt if mine else None,teach=self.teach.status(),
            job=self.job_summary() if mine else None)

    def job_summary(self):
        job=self.rt.jobs.get(self.last_job) or {}
        if not job:return None
        result=job.get('result') or {}
        value=result.get('value',result.get('result',result)) if isinstance(result,dict) else {}
        err=value.get('error') if isinstance(value,dict) else None
        return dict(status=job.get('status'),operation=job.get('operation'),ok=value.get('ok') if isinstance(value,dict) else None,
                    error_code=err.get('code') if isinstance(err,dict) else None,
                    error=job.get('error') or (err.get('message') if isinstance(err,dict) else err),id=self.last_job)

    def dispatch(self, action, args, fn):
        generation = self.rt._abort_generation
        from robol2l_deploy.operator import MANUAL_TASK
        from robol2l_deploy.physical import authorize
        def invoke(_):
            if generation != self.rt._abort_generation:
                raise ValueError('station_or_control_changed')
            if self.rt.adapter.synthetic:
                self.rt.adapter.allow_motion = self.rt.allow_motion = True
            else:
                authorize(self.rt, MANUAL_TASK.task_name, 'Manual control: '+action)
                self.op.require_manual_policy()
            if generation != self.rt._abort_generation:
                raise ValueError('station_or_control_changed')
            return fn()
        return self.rt._submit(uuid4().hex, 'manual:'+action, args, invoke=invoke)

    def mark(self,action,args):
        self.rt.event('manual_control',action=action,parameters=args,experiment=self.scope())
        self.exp.record_manual_positioning(action,args)

    def command(self, msg, token):
        if not self.enabled:raise PermissionError('manual_authority_disabled')
        fields(msg,'epoch','version','run','action','args')
        if (msg['epoch']!=self.station_epoch() or type(msg['version']) is not int or msg['version']!=self.version or msg['run']!=self.scope()):
            raise ValueError('station_or_control_changed')
        action,args=msg['action'],msg['args']
        if action=='take':
            fields(args,'replace')
            if type(args['replace']) is not bool or (self.owner and not args['replace']):raise ValueError('another_operator_has_control')
            if self.exp.active():self.exp.pause(self.scope())
            if self.cap.thread and self.cap.thread.is_alive():self.cap.pause()
            self.plan=None
            self.last_job=None
            self.reset_cursor=None
            self.owner=secrets.token_hex(32)
            self.version+=1
            self.receipt='Waiting for active operations to finish' if self.active_worker() or self.rt.health_snapshot()['busy'] else 'Manual control acquired'
            self.mark('take_control',{})
            return dict(token=self.owner)
        if not self.owner or not secrets.compare_digest(token or '',self.owner):raise PermissionError('manual_control_required')
        # A sequence number is consumed even for a failed or uncertain operation.
        self.version+=1
        plan=self.plan
        self.plan=None
        if action=='release':
            fields(args)
            if self.teach.token or self.active_worker() or self.rt.health_snapshot()['busy']:raise ValueError('wait_for_active_operation')
            self.op.revoke()
            if self.exp.active():
                with self.exp.lock:
                    self.exp.stop.set()
                    self.exp._failed_model_call=None
                    self.exp._generation_resume=None
                    self.exp.save('paused',pending=None,reason='manual_control_released_fresh_observation_required')
            self.mark('return_control',{})
            self.owner=None
            return {'released':True}
        if action=='hold':
            fields(args,'side')
            if not self.teach.token or self.teach.side!=args['side']:raise ValueError('no_guidance_on_selected_arm')
            self.teach.hold()
            self.mark('hold',{})
            self.receipt='Hold requested'
            return {}
        if action=='restore':
            fields(args)
            self.ready(restoring=True)
            if not self.rt.paused and not self.rt._execution_abort.is_set():raise ValueError('controls_already_restored')
            with self.rt.lease(), self.rt._cancel_lock:
                if (msg['epoch']!=self.station_epoch() or self.rt.closed or self.rt.emergency_stopped
                        or self.rt.faulted or self.rt.recovery_requires_inspection or self.rt.data_fault):
                    raise ValueError('station_interlock_active')
                self.rt._execution_abort.clear()
                self.rt._experiment_end_abort=False
                self.rt.pause(False)
            self.mark('restore_controls',{})
            self.receipt='Controls restored · experiment remains paused'
            return {}
        self.ready()
        self.reset_cursor=None
        self.receipt=None
        self.last_job=None
        if action=='reset':
            if self.exp.active():
                fields(args,'target')
                if args['target']!='experiment':raise ValueError('reset_target_changed')
                cursor=(self.scope(),len((self.exp.state or {}).get("interventions",[])))
                self.exp.return_to_initial(self.scope(),True)
                self.reset_cursor=cursor
                self.last_job=None
            else:
                fields(args,'target',*(['speed_multiplier'] if 'speed_multiplier' in args else []))
                speed=number(args.get('speed_multiplier',0.3))
                if speed<=0:raise ValueError('positive_finite_return_speed_required')
                job=self.exp.fixed_initial_pose.submit_return(uuid4().hex,args['target'],speed)
                self.last_job=job['id']
            self.mark('reset_only',args)
            self.receipt='Reset requested · no automatic continuation'
            return {}
        if action=='read':
            fields(args)
            self.rt.get_robot_state()
            self.receipt='Encoders refreshed'
            return {}
        side=args.get('side') if isinstance(args,dict) else None
        if side not in ('left','right'):raise ValueError('select_arm')
        if action=='guide':
            fields(args,'side')
            self.teach.prepare(side,delayed=True)
            self.mark('guide',args)
            self.receipt='Guidance countdown started'
            return {}
        if action=='gripper':
            fields(args,'side','percent')
            pos=number(args['percent'])/100
            if not 0<=pos<=1:raise ValueError('opening_out_of_range')
            job=self.dispatch('gripper',args,lambda:self.rt.set_gripper(pos,arm=side))
            self.last_job=job['id']
        elif action in ('plan_joint','plan_pose'):
            # Read state again at planning time; do not build a goal from stale UI telemetry.
            state=self.rt.get_robot_state()
            if action=='plan_joint':
                fields(args,'side','joint','delta_deg',*(['speed'] if 'speed' in args else []))
                j=args['joint']
                if type(j) is not int or not 1<=j<=6:raise ValueError('invalid_joint')
                goal=state.joint_positions[side].copy()
                goal[j-1]+=math.radians(number(args['delta_deg']))
            else:
                fields(args,'side','xyz','wxyz','frame',*(['speed'] if 'speed' in args else []))
                if args['frame']!=state.end_effector_poses[side].frame:raise ValueError('target_frame_changed')
                if len(args['xyz'])!=3 or len(args['wxyz'])!=4:raise ValueError('invalid_pose')
                goal=Pose([number(x) for x in args['xyz']],[number(x) for x in args['wxyz']],args['frame'])
            speed=number(args['speed']) if 'speed' in args else None
            if speed is not None and not 0<speed<=1:raise ValueError('invalid_speed_factor')
            res=self.rt.plan_motion(goal,arm=side,speed_factor=speed)
            if not res.ok:raise ValueError(res.error.message)
            pid=res.diagnostics['plan_id']
            self.plan=(pid,side,self.rt._abort_generation)
            self.last_job=None
            self.receipt='Plan ready'
            return {'plan':pid,'duration_s':res.trajectory.dt_s,'collision_checked':res.diagnostics.get('collision_checked')}
        elif action=='execute':
            fields(args,'side','plan')
            if not plan or plan!=(args['plan'],side,self.rt._abort_generation):raise ValueError('new_plan_required')
            # Only the exact trajectory produced by this operator's last plan.
            stored=self.rt.plans[plan[0]]
            if stored['binding']!=self.rt.adapter.binding():raise ValueError('new_plan_required')
            trajectory=stored['trajectory']
            def move():
                if self.rt._abort_generation!=plan[2] or stored['binding']!=self.rt.adapter.binding():raise ValueError('new_plan_required')
                return self.rt.execute_trajectory(trajectory)
            job=self.dispatch('execute',args,move)
            self.last_job=job['id']
        else:raise ValueError('unknown_manual_action')
        self.mark(action,args)
        self.receipt='Command submitted'
        return {}
