"""Platform-neutral speed validation."""
import math
from robol2l_deploy.common.errors import ApiError, ErrorCode

def resolve_speed_factor(requested,default=.05,maximum=1.):
    value=default if requested is None else requested
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not 0<value<=maximum:
        raise ApiError(ErrorCode.INVALID_REQUEST,'speed_factor_out_of_range',
            details={'requested':str(value),'allowed':'0 < speed_factor <= '+str(maximum),'default':default})
    return float(value)

