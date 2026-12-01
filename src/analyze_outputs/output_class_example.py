
# - gridcell_results:
#     - 127_230
#         - spin01.pkz
#         - spin10.pkz
#         - spin36.pkz
#         - run_1990.pkz
#         - run_1991.pkz
#         - run_2015.pkz
#         - run_2016.pkz
#     - 128_232
#         - spin01.pkz
#         - spin10.pkz
#         - spin35.pkz
#         - run_1990.pkz
#         - run_1991.pkz
#         - run_2015.pkz
#         - run_2016.pkz
# - spinup_start_state.pkz
# - spinup_end_state.pkz
# - pls_attrs_1000.csv
# - logfile.txt

# - post_processing:
#     - spinup_start_state.csv
#     - spinup_end_state.csv
#     - gridcells_csvs:
#         - 128_232:
#             - daily_experiment.csv
#             - daily_spinup.csv
#         - 127_230:
#             - daily_experiment.csv
#             - daily_spinup.csv
#     - nc_outputs (cada nc tem dimensões x,y,time)
#         - evapt.nc
#         - npp.nc
#         - gpp.nc

# Quando rodar caete, salvar informações da rodada além do log....




from __future__ import annotations

import csv
import os
import re
import shutil
import time
from datetime import date, timedelta
from pathlib import Path

from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np
from joblib import load

import logging
import colorlog

import sys
from loguru import logger


# -------------------
#     Setup Log
# -------------------

# Remove o handler padrão para evitar logs duplicados
logger.remove()

LOG_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
    "<cyan>{function}</cyan> - "
    "<level>{message}</level>"
)

# 1. Console: colorido e formatado
logger.add(
    sys.stderr,
    format=LOG_FORMAT,
    colorize=True,
    level="DEBUG"
)

# 2. Arquivo: mesmo conteúdo, mas sem cores (texto puro)
logger.add(
    "meu_log.log",
    format=LOG_FORMAT,
    colorize=False,
    mode="w",  # "w" para sobrescrever a cada execução
    level="DEBUG"
)

# -------------------
#      Classes
# -------------------
    
class gridcell_output_folder:
    
    def __init__(self, folder_path):
        self.gridcell_id = None
        self.gridcell_folder_path = Path(folder_path).resolve()
        # Post processing folder is located at output folder (which is parent
        # ...from gridcell_folder_path)
        self.gridcell_post_processing_folder_path = \
            self.gridcell_folder_path.parent / \
            "post_processing" / \
            os.path.basename(self.gridcell_folder_path)

        self.pkzs_column_names = []
        self.csvs_were_generated = False
        self.pkzs_filepaths = []
        self.pkzs_spinup_filenames = []
        self.pkzs_experiment_filenames = []

        self.csv_daily_path = self.gridcell_post_processing_folder_path / "daily_experiment.csv"
        self.csv_area_path = self.gridcell_post_processing_folder_path / "area_experiment.csv"
                
        self.generated_daily_csv = True if self.csv_daily_path.exists() else False
        self.generated_area_csv = True if self.csv_area_path.exists() else False

    
        # Change these values if your run has a different spinup or time range.
        self.FIRST_SPIN = 36
        self.START_YEAR = 1979
        self.END_YEAR = 2016
        self.TIME_ORIGIN = date(1860, 1, 1)  # CAETÊ date reference for 'sind'
        self.SPIN_FILENAME = re.compile(r"spin(\d+)\.pkz$")

        # Check if gridcell folder is a directory
        if not self.gridcell_folder_path.is_dir():
            raise SystemExit(f"Directory does not exist: {self.gridcell_folder_path}")

        # Check experiment start and end years
        if self.START_YEAR > self.END_YEAR:
            error_msg = f"START_YEAR ({self.START_YEAR}) must not exceed END_YEAR ({self.END_YEAR})!"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Get all pkz filepaths
        self.pkzs_filepaths = self._list_all_pkz_files()

        # Separate pkzs into spinup and experiment
        self._separate_pkzs_filenames_into_spin_and_experiment()

        # Check if all pkz columns are equal
        self._validate_pkzs_column_names()

   
    def _list_all_pkz_files(self):
        """Function to get all 'spin....pkz' filepaths."""

        files = []
        for path in self.gridcell_folder_path.iterdir():
            match = self.SPIN_FILENAME.fullmatch(path.name)
            if match and int(match.group(1)) >= self.FIRST_SPIN:
                files.append((int(match.group(1)), path))
        files = [path for _, path in sorted(files)]

        if not files:
            raise SystemExit(f"No spin files found from spin{self.FIRST_SPIN:02d}.pkz onward")

        return files


    def _separate_pkzs_filenames_into_spin_and_experiment(self):
        for f in self.pkzs_filepaths:
            m = re.search(r'spin(\d+)\.pkz', f.name)
            if m:
                num = int(m.group(1))
                if num <= 35:
                    self.pkzs_spinup_filenames.append(f)
                else:
                    self.pkzs_experiment_filenames.append(f)


    def _validate_pkzs_column_names(self):
        """Get column names from all pkz files and check integrity."""

        # Get all column names in parallel
        column_names_all_pkzs, pkz_filepaths = self.read_pkzs_parallel(debug_console=False, return_just_column_names = True)

        # Get column names of first pkz file
        first_pkz_column_names = column_names_all_pkzs[0]
        first_pkz_filename = pkz_filepaths[0]
        
        # Check if column names match
        for column_names, pkz_filepath in zip(column_names_all_pkzs[1:], pkz_filepaths[1:]):
            if not np.array_equal(first_pkz_column_names, column_names):
                error_msg = f"Column names in file '{pkz_filepath}' differ from the first pk file '{first_pkz_filename}'"
                logger.error(error_msg)
                raise ValueError(error_msg)

        # At this point, all pkz column names are equal! So set self.pkzs_column_names
        # ... with first_pkz_column_names
        self.pkzs_column_names = first_pkz_column_names


    # def _validate_folder_structure():
    #     # Precisa ter arquivos que começam com spin%d.pkz 
    #     # Precisa ter arquivos que começam com experiment_%d.pkz 
    #     ...


        
    def _get_daily_columns(self, data: dict, n_days: int, day_indices: list[int]):
        """Return daily cell-level variables; skip the PLS-scale arrays."""
        result = {}
        for name, value in data.items():
            if name == "area":
                continue
            array = np.asarray(value)
            if array.ndim == 1 and array.shape[0] == n_days:
                result[name] = array[day_indices]
            elif array.ndim == 2 and array.shape[-1] == n_days and array.shape[0] <= 20:
                for component in range(array.shape[0]):
                    result[f"{name}_{component + 1}"] = array[component, day_indices]
        return result


    def read_pkzs_parallel(self, max_workers=8, debug_console=False, return_just_column_names = False):
        """Load all experiment pkz files in parallel and return the list of dicts."""
        if debug_console:
            logger.info("Reading pkzs...", flush=True)

        def _read_just_column_names(pkz_filepath):
            pkz_data = load(pkz_filepath)
            # ret = list(pkz_data.keys())
            column_names = np.asarray([k for k in pkz_data.keys()])
            return column_names, pkz_filepath

        def _read_pkz(pkz_filepath):
            return load(pkz_filepath), pkz_filepath

        t0 = time.perf_counter()
        n_workers = min(max_workers, len(self.pkzs_experiment_filenames))
        with ThreadPoolExecutor(max_workers=n_workers) as executor:
            if (return_just_column_names):
                res = list(executor.map(_read_just_column_names, self.pkzs_experiment_filenames))
                all_data, pkz_filepaths = zip(*res)
            else:
                res = list(executor.map(_read_pkz, self.pkzs_experiment_filenames))
                all_data, pkz_filepaths = zip(*res)
        elapsed = time.perf_counter() - t0

        if debug_console:
            logger.success(f"All {len(self.pkzs_experiment_filenames)} pkzs were read in {elapsed:.4f} seconds")
        
        all_data = list(all_data)
        pkz_filepaths = list(pkz_filepaths)

        return all_data, pkz_filepaths


    def generate_daily_csv(self, all_data, debug_console=False):
        """Write daily_experiment.csv using the already-loaded pkz data."""
        if debug_console:
            logger.info("Generating daily CSV...")

        t0 = time.perf_counter()

        seen_dates = set()
        daily_header = None
        processed = 0

        with self.csv_daily_path.open("w", newline="", encoding="utf-8",
                        buffering=1024 * 1024) as daily_file:
            writer = csv.writer(daily_file)

            for path, data in zip(self.pkzs_experiment_filenames, all_data):
                if "sind" not in data or "area" not in data:
                    error_msg = f"Missing 'sind' or 'area' in {path.name}"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                area = np.asarray(data["area"])
                if area.ndim != 2:
                    error_msg = f"Expected area to be 2D (PLS, days): {path.name}, {area.shape}"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                _, n_days = area.shape

                start_index = int(data["sind"])
                dates = [self.TIME_ORIGIN + timedelta(days=start_index + i)
                        for i in range(n_days)]
                selected = [i for i, d in enumerate(dates)
                            if self.START_YEAR <= d.year <= self.END_YEAR]
                if not selected:
                    continue

                selected_dates = [dates[i] for i in selected]
                overlap = seen_dates.intersection(selected_dates)
                if overlap:
                    error_msg = f"Duplicate date {min(overlap)} in {path.name}; check FIRST_SPIN"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                seen_dates.update(selected_dates)

                columns = self._get_daily_columns(data, n_days, selected)
                current_header = ["date", "year", "spin"] + list(columns)

                if daily_header is None:
                    daily_header = current_header
                    writer.writerow(daily_header)
                elif current_header != daily_header:
                    error_msg = f"Variable list changed in {path.name}"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                columns_lists = {k: v.tolist() for k, v in columns.items()}

                for row, index in enumerate(selected):
                    date_str = selected_dates[row].isoformat()
                    writer.writerow(
                        [date_str, selected_dates[row].year, path.name]
                        + [values[row] for values in columns_lists.values()]
                    )

                processed += 1

        if processed == 0:
            self.csv_daily_path.unlink(missing_ok=True)
            
            error_msg = f"No data found within the requested years for gridcell '{self.gridcell_post_processing_folder_path.name}'"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Check if CSV was generated
        self.generated_daily_csv = True if self.csv_daily_path.exists() else False
        
        elapsed = time.perf_counter() - t0

        if debug_console:
            logger.success(f"Generated daily CSV. It took {elapsed:.4f} seconds", flush=True)

        return processed, elapsed


    def generate_area_csv(self, all_data, debug_console=False):
        """Write area_experiment.csv using the already-loaded pkz data."""
        if debug_console:
            logger.info("Generating area CSV...")

        t0 = time.perf_counter()

        seen_dates = set()
        area_header = None
        processed = 0

        with self.csv_area_path.open("w", newline="", encoding="utf-8",
                        buffering=1024 * 1024) as area_file:
            writer = csv.writer(area_file)

            for path, data in zip(self.pkzs_experiment_filenames, all_data):
                if "sind" not in data or "area" not in data:
                    error_msg = f"Missing 'sind' or 'area' in {path.name}"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                area = np.asarray(data["area"])
                if area.ndim != 2:
                    error_msg = f"Expected area to be 2D (PLS, days): {path.name}, {area.shape}"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                n_pls, n_days = area.shape
                area_T = area.T  # view (n_days, n_pls); no copy

                start_index = int(data["sind"])
                dates = [self.TIME_ORIGIN + timedelta(days=start_index + i)
                        for i in range(n_days)]
                selected = [i for i, d in enumerate(dates)
                            if self.START_YEAR <= d.year <= self.END_YEAR]
                if not selected:
                    continue

                selected_dates = [dates[i] for i in selected]
                overlap = seen_dates.intersection(selected_dates)
                if overlap:
                    error_msg = f"Duplicate date {min(overlap)} in {path.name}; check FIRST_SPIN"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                seen_dates.update(selected_dates)

                current_header = ["date"] + [f"pls_{i:04d}" for i in range(n_pls)]
                if area_header is None:
                    area_header = current_header
                    writer.writerow(area_header)
                elif current_header != area_header:
                    error_msg = f"Number of PLSs changed in {path.name}"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                for row, index in enumerate(selected):
                    date_str = selected_dates[row].isoformat()
                    writer.writerow([date_str, *area_T[index]])

                processed += 1

        if processed == 0:
            self.csv_area_path.unlink(missing_ok=True)
            
            error_msg = f"No data found within the requested years for gridcell '{self.gridcell_post_processing_folder_path.name}'"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Check if CSV was generated
        self.generated_area_csv = True if self.csv_area_path.exists() else False

        elapsed = time.perf_counter() - t0

        if debug_console:
            logger.success(f"Area CSV was generated. It took {elapsed:.4f} seconds")

        return processed, elapsed


class CAETEOutputs:

    def __init__(self, output_folder_path, num_workers = os.cpu_count()):
        self.gridcells = None
        # self.npls = None
        # self.input_arguments = None
        self.output_folder_path = Path(output_folder_path).resolve()
        self.pkzs_column_names = None
        self.num_workers = num_workers
    
        self._gridcells_results_folder = "gridcell_results"
        self._state_start_filename = "CAETE_STATE_START.pkz"
        self._state_end_filename = "CAETE_STATE_END.pkz"
        
        self.ESTIMATED_SIZE_FOR_DAILY_CSV_IN_BYTES = 17887656
        self.ESTIMATED_SIZE_FOR_AREA_CSV_IN_BYTES  = 637657983
        self.ESTIMATED_TIME_TO_GENERATE_CSVS_FOR_ONE_GRIDCELL_IN_S = 28

        logger.debug(f"Using {self.num_workers} CPUs to process.")
    
        # Check if output folder is a directory
        if not self.output_folder_path.is_dir():
            raise SystemExit(f"Directory does not exist: {output_folder_path}")

        # Get all gridcells folder names
        self.gridcells = [
            p for p in os.listdir(self.output_folder_path)
            if os.path.isdir(os.path.join(self.output_folder_path, p)) and p.startswith("gridcell")
        ]

        # Check if all pkzs columns matches
        self._check_pkzs_columns()


    def _check_pkzs_columns(self):
        logger.info("Checking pkz columns consistency...")
        
        # Get first gridcell folder column names
        first_gridcell_folder = self.gridcells[0]
        grd_out_folder = gridcell_output_folder(self.output_folder_path / first_gridcell_folder)
        first_gridcell_column_names = np.asarray(grd_out_folder.pkzs_column_names)

        # TODO limit checking pkzs
        # TODO limit checking pkzs
        # TODO limit checking pkzs
        # TODO limit checking pkzs
        filtered_gridcells = self.gridcells
        # # Check only 3 pkz files
        # filtered_gridcells = [self.gridcells[10], self.gridcells[20], self.gridcells[30]]
        
        # For the other gridcell folders, check if columns names match
        for gridcell_folder in filtered_gridcells:
            grd_out_folder = gridcell_output_folder(self.output_folder_path / gridcell_folder)
            gridcell_column_names = np.asarray(grd_out_folder.pkzs_column_names)

            if not np.array_equal(first_gridcell_column_names, gridcell_column_names):
                error_msg = f"Column names in gridcell '{gridcell_folder}' differ from the first gridcell '{first_gridcell_folder}'"
                logger.error(error_msg)
                raise ValueError(error_msg)

        # At this point, all gridcells pkzs column names are equal! So set self.pkzs_column_names
        # ... with first_gridcell_column_names
        self.pkzs_column_names = first_gridcell_column_names
        
        return True


    def check_if_all_csvs_were_generated(self):
        gridcell_ids_of_generated_daily_csvs = []
        gridcell_ids_of_generated_area_csvs = []
        for gridcell_folder in self.gridcells:
            grd_output = gridcell_output_folder(self.output_folder_path / gridcell_folder)
            if grd_output.generated_daily_csv:
                gridcell_ids_of_generated_daily_csvs.append(gridcell_folder)
            if grd_output.generated_area_csv:
                gridcell_ids_of_generated_area_csvs.append(gridcell_folder)

        logger.info("Generated CSVs:")
        logger.info(f"  Gridcells count: {len(self.gridcells)}")
        logger.info(f"  Generated daily CSVs: {len(gridcell_ids_of_generated_daily_csvs)}")
        if len(gridcell_ids_of_generated_daily_csvs) != len(self.gridcells):
            diff = list(set(self.gridcells) - set(gridcell_ids_of_generated_daily_csvs))
            logger.info(f"    Missing daily CSVs gridcells ids: {diff}")
        logger.info(f"  Generated area CSVs: {len(gridcell_ids_of_generated_area_csvs)}")
        if len(gridcell_ids_of_generated_area_csvs) != len(self.gridcells):
            diff = list(set(self.gridcells) - set(gridcell_ids_of_generated_area_csvs))
            logger.info(f"    Missing area CSVs gridcells ids: {diff}")


        # TODO Finish missing ids
        # TODO Finish missing ids
        # TODO Finish missing ids
        

    def _check_estimated_time_and_space_with_user(self, estimated_size_bytes, estimated_time_s):
        estimated_size_GB = estimated_size_bytes / (1024**3)
        estimated_time_min = estimated_time_s / 60

        estimated_time_string = ""
        if estimated_time_min < 1:
            estimated_time_string = f"{estimated_time_s:.2f} seconds"
        else:
            estimated_time_string = f"{estimated_time_min:.2f} min"

        # Check storage available space
        total, used, free = shutil.disk_usage(Path(self.output_folder_path).resolve())
        # total_gb     = total     / (1024 ** 3)
        # used_gb      = used      / (1024 ** 3)
        free_GB = free / (1024**3)
        
        # Check if estimated total size is greater than available disk space
        if (estimated_size_bytes > free):
            error_msg = f"Total estimated size for all CSV files ({estimated_size_GB:.2f}GB) are greater than the available disk space ({free_GB}GB)!"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Check if user wants to continue
        while True:
            i = input(f"Total estimated size is {estimated_size_GB:.2f} GB and the estimated time is {estimated_time_string}. Do you want to continue? (y/n): ")
            if i == 'y':
                return True
            elif i == 'n':
                return False
            else:
                pass


    def generate_csvs_for_gridcell_folder(self, gridcell_folder, debug_console=False, generate_daily_csv=True, generate_area_csv=False):
        """Process one gridcell: read pkz files, then write the requested CSVs."""

        # Check if parameter gridcell_folder is a valid gridcell
        if not gridcell_folder in self.gridcells:
            error_msg = f"Gridcell folder {gridcell_folder} does not exist on gridcells list!"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)

        start_time = time.perf_counter()

        if debug_console:
            if generate_area_csv:
                logger.info(F"Generating daily and area CSVs for gridcell '{gridcell_folder}'...")
            else:
                logger.info(F"Generating daily CSV for gridcell '{gridcell_folder}'...")

        # Instantiate the gridcell handler and ensure the output folder exists
        grd = gridcell_output_folder(self.output_folder_path / gridcell_folder)
        grd.gridcell_post_processing_folder_path.mkdir(parents=True, exist_ok=True)

        # Phase 1: load all pkz files in parallel (I/O-bound)
        all_data, _ = grd.read_pkzs_parallel(debug_console = debug_console)

        # Phase 2: write the requested CSVs.
        # Both functions raise ValueError if no data falls within the requested years,
        # so there's no need to check their return values here.
        if generate_daily_csv:
            grd.generate_daily_csv(all_data, debug_console = debug_console)
        if generate_area_csv:
            grd.generate_area_csv(all_data, debug_console = debug_console)

        elapsed = time.perf_counter() - start_time

        if debug_console:
            logger.success(f"Total processing time = {elapsed:.4f} seconds! CSV file(s) was(were) saved in: {grd.gridcell_post_processing_folder_path.resolve()}")


    def generate_csvs_for_all_gridcells(self, debug_console = False, generate_daily_csv=True, generate_area_csv=False):

        if not generate_daily_csv and not generate_area_csv:
            logger.warning(f"When generating CSV files, at least one of the function parameters 'generate_daily_csv' ({generate_daily_csv}) or 'generate_area_csv' ({generate_area_csv}) must be True!")
            return False

        # Estimated size and time for all gridcells
        estimated_size_for_all_gridcells_in_bytes = (self.ESTIMATED_SIZE_FOR_DAILY_CSV_IN_BYTES + self.ESTIMATED_SIZE_FOR_AREA_CSV_IN_BYTES) * len(self.gridcells)
        estimated_time_for_all_gridcells_in_s = self.ESTIMATED_TIME_TO_GENERATE_CSVS_FOR_ONE_GRIDCELL_IN_S * len(self.gridcells) / self.num_workers

        # Check if user wants to continue
        if not self._check_estimated_time_and_space_with_user(estimated_size_for_all_gridcells_in_bytes, estimated_time_for_all_gridcells_in_s):
            return False

        # Process each gridcell
        
        # No use of parallel processing here because it is being used inside each
        # ... gridcell call when reading pkzs files. Otherwise we would have I/O saturation.
        
        start_time = time.perf_counter()

        logger.info("Generating gridcells CSVs...")
        for gridcell_folder in self.gridcells:
            self.generate_csvs_for_gridcell_folder(gridcell_folder, debug_console = debug_console, generate_daily_csv = generate_daily_csv, generate_area_csv = generate_area_csv)

        # After creating all csvs, check if they were generated
        self.check_if_all_csvs_were_generated()

        elapsed = time.perf_counter() - start_time
        logger.success(f"Total processing time = {elapsed:.4f} seconds!")
        

    def generate_netcdfs_from_all_gridcells(self, vars = ["npp", "gpp"]):
        proj = "WGS84"
        ...

        # if not self._all_csvs_were_generated:
        #     throw error que precisa chamar "generate_csvs_for_all_gridcell()" antes!

        # # Faz uma estimativa de tamanho e pede se sim
        # self._get_storage_available_space_in_bytes()

        # Pra cada variável:
        #     Verifica se esse nc já foi gerado, vê as variáveis dele e vê quais variáveis vai gerar agora. Se for diferente, sobreescreve..
        
        # Precisa dos csvs? Ou Lê diretamente dos pkzsz filtrando variáveis????
        

# -------------------
#       Main
# -------------------

if __name__ == "__main__":
    out = CAETEOutputs("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws")
    # out = CAETEOutputs("/home/amazonfaceme/luanaluz/git/CAETE-bacia/outputs/HISTORICAL-RUN-OLD-500")

    # logger.info(out.gridcells)
    # logger.info(out.output_folder_path)ting daily CSV for gr
    # logger.info(out.pkzs_column_names)

    # out.generate_csvs_for_gridcell_folder("gridcell186-239", debug_console = True)

    out.generate_csvs_for_all_gridcells(generate_daily_csv = False, debug_console = True)

    # logger.debug("Mensagem de debug")
    # logger.info("Mensagem informativa")
    # logger.success("Operação concluída com sucesso")   # nível extra do Loguru
    # logger.warning("Atenção")
    # logger.error("Algo deu errado")
    # logger.critical("Falha crítica")