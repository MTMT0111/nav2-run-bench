"""Map Humble NavigateToPose client messages to bench events without sending goals."""

from nav_bench import validate


def xy(stamped):
    """Extract planar map coordinates from a PoseStamped."""
    point = stamped.pose.position
    return [point.x, point.y]


class Nav2Events:
    """Bind one run to the UUID supplied to send_goal_async by its client."""

    def __init__(self, run_id, goal_uuid):
        self.run_id = run_id
        self.goal_id = bytes(goal_uuid.uuid).hex()

    def _event(self, t_ns, kind, **fields):
        event = dict(run_id=self.run_id, goal_id=self.goal_id, t_ns=t_ns, event=kind, **fields)
        validate(event, 1)
        return event

    def _check_id(self, message):
        if bytes(message.goal_id.uuid).hex() != self.goal_id:
            raise ValueError("callback UUID belongs to another goal")

    def goal(self, t_ns, request, start, map_id):
        """Read a NavigateToPose.Goal and a measured PoseStamped at dispatch."""
        frame = request.pose.header.frame_id
        if frame != start.header.frame_id:
            raise ValueError("start and target frames differ")
        return self._event(t_ns, "goal", map_id=map_id, frame=frame,
                           start=xy(start), target=xy(request.pose))

    def response(self, t_ns, handle):
        """Read the ClientGoalHandle returned by the send-goal future."""
        self._check_id(handle)
        if handle.accepted:
            return self._event(t_ns, "accepted")
        return self._event(t_ns, "result", status="rejected")

    def feedback(self, t_ns, message):
        """Use the stamped current pose in the feedback callback wrapper."""
        self._check_id(message)
        pose = message.feedback.current_pose
        return self._event(t_ns, "pose", frame=pose.header.frame_id, position=xy(pose))

    def result(self, t_ns, response, final_pose=None):
        """Read a result future response and an optional independent end measurement."""
        from action_msgs.msg import GoalStatus

        terminal = {
            GoalStatus.STATUS_SUCCEEDED: "succeeded",
            GoalStatus.STATUS_CANCELED: "canceled",
            GoalStatus.STATUS_ABORTED: "aborted",
        }
        if response.status not in terminal:
            raise ValueError("expected a terminal action result")
        fields = {}
        if final_pose is not None:
            fields.update(frame=final_pose.header.frame_id, position=xy(final_pose))
        return self._event(t_ns, "result", status=terminal[response.status], **fields)

    def timeout(self, t_ns):
        """Record an explicit client deadline, without canceling or moving a robot."""
        return self._event(t_ns, "result", status="timed_out")
