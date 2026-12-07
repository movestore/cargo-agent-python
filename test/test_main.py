import json
import os
import shutil
import tempfile
import time
from unittest import TestCase

from main import start_observer
from src.cargo_agent_event_handler import CargoAgentEventHandler
from test.config.definitions import ROOT_DIR


class TestStartObserver(TestCase):
    """
    In an execution pod the App and the cargo-agent start side by side. A fast App writes its output
    before the cargo-agent's observer runs, and the observer only reports changes from then on.
    """

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.output_file = self.__tmp_file('output_file')
        self.result_file = self.__tmp_file('cargo-agent.json')
        self.handler = CargoAgentEventHandler(
            output_file_name=self.output_file,
            result_json_file_name=self.result_file,
            analyze_file_type_slug='moving_pandas_trajectory_collection',
            working_copy=self.__tmp_file('working_copy')
        )
        self.observer = None

    def tearDown(self) -> None:
        if self.observer is not None:
            self.observer.stop()
            self.observer.join()
        self.tmp.cleanup()

    def test_it_should_analyze_an_output_file_written_before_the_observer_starts(self):
        # prepare: the App was faster than the cargo-agent
        shutil.copyfile(self.__fixture('input1_LatLon.pickle'), self.output_file)

        # execute
        self.observer = start_observer(event_handler=self.handler, listen_on=self.output_file)

        # verify: no file event will follow, so the result has to be there already
        self.assertTrue(os.path.isfile(self.result_file), 'no result written')
        actual = self.__read_result()
        self.assertEqual(3243, actual[0]['positions_total_number'])

    def test_it_should_analyze_a_later_change_of_the_output_file(self):
        # prepare
        shutil.copyfile(self.__fixture('input1_LatLon.pickle'), self.output_file)
        self.observer = start_observer(event_handler=self.handler, listen_on=self.output_file)

        # execute: the same file changes once the observer runs
        shutil.copyfile(self.__fixture('input4_LatLon.pickle'), self.output_file)

        # verify: the second analysis rewrites the result
        actual = self.__await_positions_total_number(expected=7770)
        self.assertEqual(7770, actual)

    def test_it_should_not_write_a_result_without_an_output_file(self):
        # execute: the App is still running
        self.observer = start_observer(event_handler=self.handler, listen_on=self.output_file)

        # verify: the start-up check must not take the fail-safe path for a file that is not there yet
        actual = os.path.exists(self.result_file)
        self.assertFalse(actual)

    def __await_positions_total_number(self, expected: int, timeout_seconds: float = 10) -> int | None:
        """
        Polls the result file, which the observer thread writes asynchronously.

        :return: the last `positions_total_number` seen, `None` if there was none
        """
        seen = None
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            try:
                result = self.__read_result()
                seen = result[0].get('positions_total_number') if len(result) > 0 else None
            except (FileNotFoundError, json.JSONDecodeError):
                # not written yet, or caught between truncate and write
                pass
            if seen == expected:
                break
            time.sleep(0.1)
        return seen

    def __read_result(self) -> list:
        with open(self.result_file) as result:
            return json.load(result)

    def __tmp_file(self, name: str) -> str:
        return os.path.join(self.tmp.name, name)

    @staticmethod
    def __fixture(name: str) -> str:
        return os.path.join(ROOT_DIR, 'test', 'resources', 'moving_pandas_trajectory_collection', name)
