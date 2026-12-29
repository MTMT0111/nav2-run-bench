"""Serialize synthetic Humble action messages, then check their offline conversion."""

from types import SimpleNamespace
import unittest

from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import NavigateToPose
from rclpy.serialization import deserialize_message, serialize_message
from unique_identifier_msgs.msg import UUID

from nav_bench import evaluate
from nav2_events import Nav2Events


def round_trip(msg):
    return deserialize_message(serialize_message(msg), type(msg))


def pose(x, y):
    value = PoseStamped()
    value.header.frame_id = "map"
    value.pose.position.x = float(x)
    value.pose.position.y = float(y)
    value.pose.orientation.w = 1.0
    return value


class TestNav2(unittest.TestCase):
    def setUp(self):
        uid = UUID(uuid=list(range(16)))
        self.adapter = Nav2Events("fixture", uid)
        request = round_trip(NavigateToPose.Goal(pose=pose(3, 4)))
        self.start = self.adapter.goal(0, request, pose(0, 0), "synthetic")
        self.handle = SimpleNamespace(accepted=True, goal_id=uid)
        self.accept = self.adapter.response(1, self.handle)
        msg = NavigateToPose.Impl.FeedbackMessage()
        msg.goal_id = uid
        msg.feedback.current_pose = pose(3, 0)
        self.feedback = self.adapter.feedback(2, round_trip(msg))

    def test_real_message_types_and_terminal_status(self):
        for status, expected in [(GoalStatus.STATUS_SUCCEEDED, "succeeded"),
                                 (GoalStatus.STATUS_ABORTED, "aborted"),
                                 (GoalStatus.STATUS_CANCELED, "canceled")]:
            response = round_trip(NavigateToPose.Impl.GetResultService.Response(status=status))
            end = self.adapter.result(3, response, final_pose=pose(3, 4))
            row = evaluate([self.start, self.accept, self.feedback, end])["attempts"][0]
            self.assertEqual(row["outcome"], expected)
            self.assertEqual(row["sampled_path_m"], 7)
            self.assertEqual(row["final_error_m"], 0)
            self.assertNotIn("position", self.adapter.result(3, response))

    def test_rejection_is_separate_from_action_failure(self):
        self.handle.accepted = False
        rejected = self.adapter.response(1, self.handle)
        self.assertEqual(evaluate([self.start, rejected])["summary"]["counts"]["rejected"], 1)
        with self.assertRaises(ValueError):
            self.adapter.result(2, NavigateToPose.Impl.GetResultService.Response())


if __name__ == "__main__":
    unittest.main(verbosity=2)
