"""Collision prediction exception for offline planning evidence."""
class CollisionPrediction(ValueError):
    def __init__(self, hits, *, stage, margin=0., **context):
        super().__init__('planning_collision_predicted')
        self.details = dict(source='geometric_prediction', check_stage=stage,
            dispatch='not_sent', frame='base', physical_contact_measured=False,
            collision_margin_m=margin, collisions=hits, **context)

