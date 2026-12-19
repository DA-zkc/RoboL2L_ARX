state = get_robot_state()
obs = get_observation()
result = {"arms": list(state.arms), "cameras": list(obs.cameras), "base": state.base_frame}
