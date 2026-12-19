# Signature reference from vendor/aspire/src/cap_harness/api.py SHA256 f9e74076e5ae60bc54a87767285e2303b5716fce7d3601b05cbf6eaba48830b6
class CapApi:

    def __init__(self, adapter: EnvironmentAdapter, *, segmentation_provider: SegmentationProvider | None=None, grasp_providers: Mapping[str, GraspProvider] | None=None, ik_providers: Mapping[str, IKProvider] | None=None, trajectory_planning_providers: Mapping[str, TrajectoryPlanningProvider] | None=None, integrated_pose_planning_providers: Mapping[str, IntegratedPosePlanningProvider] | None=None, default_camera: str='agentview', default_motion_strategy: MotionStrategy | None=None, home_joint_positions: Mapping[str, np.ndarray] | np.ndarray | None=None, recorder: object | None=None) -> None:
        pass

    def configured_providers(self) -> dict[str, object]:
        pass

    def monitor_snapshot(self) -> dict[str, object]:
        pass

    def get_task_context(self) -> TaskContext:
        pass

    def get_observation(self, camera_names: Sequence[str] | str | None=None) -> Observation:
        pass

    def get_robot_state(self) -> RobotState:
        pass

    def segment_text(self, camera_name: str, text: str) -> SegmentationSet:
        pass

    def _segment_text(self, camera_name: str, text: str, observation: Observation) -> SegmentationSet:
        pass

    def segment_points(self, camera_name: str, points_px: np.ndarray) -> SegmentationSet:
        pass

    def mask_to_point_cloud(self, mask: Segmentation | np.ndarray, camera_name: str, target_frame: str='robot_base') -> PointCloud:
        pass

    def _project_mask(self, mask: Segmentation | np.ndarray, *, camera_name: str, target_frame: str, observation: Observation) -> PointCloud:
        pass

    def estimate_geometry(self, point_cloud: PointCloud) -> ObjectGeometry:
        pass

    def crop_point_cloud(self, point_cloud: PointCloud, lower_xyz: object, upper_xyz: object) -> PointCloud:
        pass

    def generate_grasps(self, camera_name: str, mask: Segmentation | np.ndarray, *, backend: str='contact-graspnet', max_candidates: int=5) -> GraspSet:
        pass

    def _resolve_arm(self, arm: str) -> str:
        pass

    def solve_ik(self, target_pose: Pose, seed_joints: np.ndarray | None=None, *, arm: str='primary', backend: str | None=None) -> IKResult:
        pass

    def plan_motion(self, goal: Pose | np.ndarray, start_joints: np.ndarray | None=None, *, arm: str='primary', strategy: MotionStrategy | None=None, target_point_cloud: PointCloud | None=None) -> PlanResult:
        pass

    def plan_synchronized_motion(self, targets: Mapping[str, Pose | np.ndarray], strategy: MotionStrategy | None=None) -> SynchronizedPlanResult:
        pass

    def move_synchronized(self, targets: Mapping[str, Pose | np.ndarray], tolerance: float=0.01, max_steps: int=120, strategy: MotionStrategy | None=None) -> ExecutionResult:
        pass

    def step(self, action: RobotAction) -> StepResult:
        pass

    def execute_trajectory(self, trajectory: Trajectory | SynchronizedTrajectory, stop_on_termination: bool=True) -> ExecutionResult:
        pass

    def set_grippers(self, positions: Mapping[str, float]) -> ExecutionResult:
        pass

    def _gripper_target_is_holdable(self, value: float) -> bool:
        pass

    def set_gripper(self, position: float, *, arm: str='primary') -> ExecutionResult:
        pass

    def localize_object(self, query: str, *, camera_name: str | None=None, target_frame: str | None=None) -> LocalizationResult:
        pass

    def select_grasp(self, grasps: GraspSet, strategy: str='top_down') -> GraspCandidate | None:
        pass

    def move_to_joints(self, target: np.ndarray, tolerance: float=0.01, max_steps: int=120, *, arm: str='primary') -> ExecutionResult:
        pass

    def move_to_pose(self, target_pose: Pose | Mapping[str, Any], tolerance: float=0.01, max_steps: int=120, *, arm: str='primary', strategy: MotionStrategy | None=None) -> ExecutionResult:
        pass

    def _validate_pose_execution(self, execution: ExecutionResult, target_pose: Pose, tolerance: float, arm: str) -> ExecutionResult:
        pass

    def open_gripper(self, *, arm: str='primary') -> ExecutionResult:
        pass

    def close_gripper(self, *, arm: str='primary') -> ExecutionResult:
        pass

    def go_home(self, *, arm: str='primary') -> ExecutionResult:
        pass

    def register_tools(self, registry: ToolRegistry) -> ToolRegistry:
        pass

    def _stage(self, name: str, function: Any, *args: object, **kwargs: object) -> Any:
        pass

    def _planning_scene(self, *, voxel_size_m: float=0.01, target_point_cloud: PointCloud | None=None) -> PlanningScene:
        pass

    def _exclude_target_from_scene(scene_points: np.ndarray, target_points: np.ndarray) -> np.ndarray:
        pass

    def _crop_to_planning_workspace(self, points: np.ndarray, frame: str) -> np.ndarray:
        pass

    def _planning_scene_request(self, arm: str, *, target_point_cloud: PointCloud | None=None) -> PlanningScene:
        pass

    def _planning_context(self, state: RobotState) -> RobotPlanningContext:
        pass

    def _camera(self, camera_name: str | None, observation: Observation | None) -> tuple[str, Any]:
        pass

    def _remember_home(self, state: RobotState) -> None:
        pass

    def _commanded_gripper_position(self, state: RobotState, arm: str) -> float:
        pass

    def _execution_state(self, result: ExecutionResult) -> RobotState:
        pass

    def _validate_plan_start(result: PlanResult, expected_start: RobotState) -> PlanResult:
        pass

    def _bind_plan_start(result: PlanResult, public_start: RobotState) -> PlanResult:
        pass

    def _validate_synchronized_plan_start(result: SynchronizedPlanResult, expected_start: RobotState) -> SynchronizedPlanResult:
        pass

    def _start_state_mismatch(actual: RobotState, expected: RobotState) -> str | None:
        pass

    def _stale_trajectory_result(self, trajectory: Trajectory | SynchronizedTrajectory) -> ExecutionResult | None:
        pass

    def _terminal_error(terminated: bool, truncated: bool) -> ApiError:
        pass

    def _state_with_arm_joints(state: RobotState, arm: str, joints: np.ndarray) -> RobotState:
        pass

    def _normalize_synchronized_targets(targets: Mapping[str, Pose | np.ndarray], state: RobotState) -> tuple[dict[str, Pose | np.ndarray] | None, ApiError | None]:
        pass

    def _motion_options(tolerance: float, max_steps: int) -> ExecutionResult | None:
        pass

    def _with_camera_name(result: SegmentationSet, camera_name: str) -> SegmentationSet:
        pass

    def _controller_step_limits(self, start: np.ndarray, goal: np.ndarray, arm: str) -> tuple[np.ndarray, float]:
        pass

    def _segmentation_failure(message: str) -> SegmentationSet:
        pass

    def _plan_failure(code: ErrorCode, message: str, *, details: Mapping[str, object] | None=None) -> PlanResult:
        pass
