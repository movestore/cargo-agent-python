import os
import shutil
import threading
import traceback

from watchdog.events import FileCreatedEvent, FileSystemEventHandler
import logging
import json
from src.analyzer.moving_pandas_trajectory_collection.analyzer import MovingPandasAnalyzer
from src.analyzer.void.analyzer import VoidAnalyzer


class CargoAgentEventHandler(FileSystemEventHandler):

    def __init__(self, output_file_name, result_json_file_name, analyze_file_type_slug, working_copy):
        super().__init__()
        logging.info(f'init for {output_file_name}')
        self.output_file_name = output_file_name
        self.result_file_name = result_json_file_name
        self.my_working_copy = working_copy
        self.__lock = threading.Lock()
        output_type_slug_to_analyze = analyze_file_type_slug
        # is it possible to "find" the right analyzer class only based on the slug?
        # we should avoid to add a new `case` for every introduced IO type
        match output_type_slug_to_analyze:
            case "moving_pandas_trajectory_collection":
                self.analyzer = MovingPandasAnalyzer()
            case _:
                logging.warning(f'Using fallback analyzer. Don\'t know \'{output_type_slug_to_analyze}\'')
                self.analyzer = VoidAnalyzer()

    def analyze_existing_output_file(self) -> None:
        """
        Analyzes an output file the App wrote before the observer started: the observer only reports
        changes from then on. Call it after `observer.start()`, so no write falls between the two.
        A file written while both run is analyzed twice, here and by its event, which only rewrites
        the result.
        """
        if os.path.isfile(self.output_file_name):
            logging.info(f'output-file exists already: {self.output_file_name}')
            self.dispatch(FileCreatedEvent(self.output_file_name))

    def on_any_event(self, event):
        super().on_any_event(event)

        # one analysis at a time: the start-up check runs on the main thread, file events on the
        # observer's thread, and both use the same working copy and result file
        with self.__lock:
            self.__handle(event)

    def __handle(self, event):
        try:
            if not event.is_directory:
                if event.src_path == self.output_file_name:
                    if event.event_type == "created" or event.event_type == "modified":
                        logging.info(f'output-file change detected! {event}')
                        shutil.copy2(event.src_path, self.my_working_copy)
                        result = self.analyzer.analyze(path=self.my_working_copy)
                        self.__write_result(result=result)
                        return
            logging.debug(f'skipping {event}')
        except:
            logging.error(f'An exception occurred! Entering fail-safe mode.. {traceback.format_exc()}')
            self.__write_result(VoidAnalyzer().analyze(path=self.my_working_copy))

    def __write_result(self, result: dict) -> None:
        j = json.dumps(result)
        logging.info(f'result: {j}')
        with open(self.result_file_name, "w") as result_json_file:
            result_json_file.write(j)

