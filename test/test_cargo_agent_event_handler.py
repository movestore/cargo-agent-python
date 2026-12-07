import os
import tempfile
import threading
import time
from unittest import TestCase

from watchdog.events import FileModifiedEvent

from src.analyzer.base_analyzer import BaseAnalyzer
from src.cargo_agent_event_handler import CargoAgentEventHandler


class OverlapRecordingAnalyzer(BaseAnalyzer):
    """
    Records how many analyses run at the same time. Each one takes long enough to overlap with a
    second one started meanwhile.
    """

    def __init__(self):
        self.__guard = threading.Lock()
        self.__running = 0
        self.max_running = 0

    def analyze(self, path: str) -> list:
        with self.__guard:
            self.__running += 1
            self.max_running = max(self.max_running, self.__running)
        time.sleep(0.2)
        with self.__guard:
            self.__running -= 1
        return []


class TestCargoAgentEventHandler(TestCase):

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.output_file = os.path.join(self.tmp.name, 'output_file')
        with open(self.output_file, 'w') as output:
            output.write('any')
        self.sut = CargoAgentEventHandler(
            output_file_name=self.output_file,
            result_json_file_name=os.path.join(self.tmp.name, 'cargo-agent.json'),
            analyze_file_type_slug='moving_pandas_trajectory_collection',
            working_copy=os.path.join(self.tmp.name, 'working_copy')
        )
        self.analyzer = OverlapRecordingAnalyzer()
        self.sut.analyzer = self.analyzer

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_it_should_analyze_one_event_at_a_time(self):
        # prepare: the start-up check runs on the main thread, file events on the observer's thread
        event = FileModifiedEvent(self.output_file)
        threads = [threading.Thread(target=self.sut.dispatch, args=(event,)) for _ in range(2)]

        # execute
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        # verify: two analyses at once would share the working copy and the result file
        actual = self.analyzer.max_running
        self.assertEqual(1, actual)
