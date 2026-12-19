"""Read models for operator workspaces. Nothing here dispatches an operation."""
import re
SAFE_ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\Z')
PRIVATE=re.compile(r'password|credential|authorization|secret|token|api_key|base_url|session_directory|^directory$|^path$|headers|environment|api_base',re.I)
def clean(v,level=0):
    if level>14:return '[Nested detail omitted]'
    if isinstance(v,dict):return {k:clean(x,level+1) for k,x in v.items() if not PRIVATE.search(k) and k!='session_id'}
    if isinstance(v,list):return [clean(x,level+1) for x in v]
    if isinstance(v,str):
        v=re.sub(r'(?i)(Bearer\s+)[\w.-]+|\bsk-[A-Za-z0-9_-]{12,}', '[redacted]',v)
    return v
def fields(d,keys):
    return clean({k:d[k] for k in keys.split() if isinstance(d,dict) and k in d})
def experiment(d):
    if not isinstance(d,dict) or d.get('synthetic') is True:return None
    out=fields(d,'reference_material speed_default_factor speed_recommendation_factor initialization_retry_count goal criteria status attempts maximum_attempts busy reason active_replay stage node outcome operator_summary physical_task_success gate model_failure model_failure_blocks_reset model_progress reset_speed_multiplier speed_factor model_retry_supported review_retry_supported initialization_retry_available fixed_initial_pose_error recording_channels steps')
    out['session_id']=d.get('session_id');out['fixed_initial_pose']=fields(d.get('fixed_initial_pose'),'id saved_at robot_state gripper_native_readings_rad');out['versions']=[fields(v,'version status counted reason outcome')|{'revisions':len(v.get('programs') or [v])} for v in d.get('versions',[]) if isinstance(v,dict)]
    out['review_preparation_available']=bool(d.get('review_preparation_token')) and d.get('status')=='reviewing'
    return out
def record(d):
    if d.get('synthetic') is not False:raise ValueError('Physical evidence required')
    out=fields(d,'goal criteria status reason attempts maximum_attempts outcome physical_task_success operator_summary speed_factor reset_speed_multiplier model_progress model_failures model_failure events steps interventions gate initial reset_target replays active_replay versions model task_metadata reference_material record_cameras')
    out['session_id']=d['session_id']
    return out
def safety(h,c,raw):
    robot=h.get('robot') or {}
    return {'health':fields(h,'faulted paused busy recovery_requires_inspection data_fault active_operation last_operation'),
            'robot':fields(robot,'available stale native_fault client_lost can thermal_alerts power_feedback'),
            'arms':{k:fields(v,'state stale available fault holding holding_verified motors') for k,v in (robot.get('arms') or {}).items()},
            'stop':fields(c.get('software_stop') or {},'latched supported receipt manual_override'),
            'jobs':clean(raw.get('jobs',{})), 'last_execution':fields(raw.get('last_execution'),'status error endpoint_accuracy final_errors diagnostics')}
def calibration(d):
    session=(d or {}).get('session') or {}
    return {'board':clean(session.get('board',{})), 'samples':[fields(x,'id side time captured_s rms_px') for x in session.get('samples',[])],
            'report':clean(session.get('report')), 'draft_id':session.get('draft_id'), 'manual_report_save':(d or {}).get('manual_report_save') is True, 'teach':clean((d or {}).get('teach')), 'dictionaries':(d or {}).get('dictionaries',[])}
RES={'setup':('experiment/settings','experiment/presets','experiment/skills'), 'diagnostics':('operator','cap/state','evidence','manual-positioning/status'), 'recovery':('emergency-stop','recovery')}
def project(key,d):
    if key=='experiment/settings':
        return fields(d,'mode active profile_id active_profile codex_model reasoning api_test_supported')|{'profiles':{k:fields(v,'name provider model api_model connection_mode reasoning key_saved') for k,v in (d.get('profiles') or {}).items() if isinstance(v,dict)}}
    if key=='experiment/presets':return {'presets':[fields(x,'id name goal criteria speed skills speed_factor reset_speed_multiplier record record_cameras') for x in d.get('presets',[])]}
    if key=='experiment/skills':return fields(d,'active installed libraries file_count files')
    if key=='operator': return fields(d,'tools references units cap_running')
    if key=='cap/state':return fields(d,'status presentation conversation versions recent_feedback physical_task_success')|{'id':d.get('session_id')}
    if key=='evidence':return fields(d,'events artifacts')
    if key=='manual-positioning/status':return fields(d,'teach blocked_reason reset')
    return clean(d)

def positioning(value, run_id):
    if not isinstance(value,dict):return None
    reset=value.get('reset') or {}
    if reset.get('kind')=='experiment' and reset.get('session_id')!=run_id:return None
    return fields(value,'blocked_reason')|{'teach':fields(value.get('teach'),'active phase side countdown_s error can_acknowledge can_recheck_hold'),
        'reset':fields(reset,'kind available speed_multiplier status')|{'receipt':fields(reset.get('receipt'),'command_completed time')}}
