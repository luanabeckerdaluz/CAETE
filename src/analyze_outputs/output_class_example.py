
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
from tqdm.contrib.concurrent import thread_map
from tqdm import tqdm


# class pkz:

#     def __init__(self, filepath):
#         # get_columns
#         # self.columns
#         # ...

#     # self.columns = 
    
#     def read_columns(self, cols):
#         # ...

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
            raise ValueError("START_YEAR must not exceed END_YEAR!")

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
        # Get column names of first pkz file
        first_pkz_filename = self.pkzs_filepaths[0]
        pkz_data = load(first_pkz_filename)
        first_pkz_column_names = np.asarray([k for k in pkz_data.keys()])

        # For the other pkzs, check if column names match
        for pkz_filename in self.pkzs_filepaths[1:]:
            pkz_data = load(pkz_filename)
            pkz_column_names = np.asarray([k for k in pkz_data.keys()])

            if not np.array_equal(first_pkz_column_names, pkz_column_names):
                raise ValueError(
                    f"Column names in file '{pkz_filename}' differ from the first pk file '{first_pkz_filename}'"
                )

        # At this point, all pkz column names are equal! So set self.pkzs_column_names
        # ... with first_pkz_column_names
        self.pkzs_column_names = first_pkz_column_names


    def _check_if_all_csvs_were_generated(self):
        # ...
        # ...
        # ...
        # ...
        # output_folder_for_csvs = f"post_processing/{self.gridcell_id}/"
        # file.exists(f"{output_folder_for_csvs}/{self._csv_area_filename}")
        # file.exists(f"{output_folder_for_csvs}/{self._csv_daily_filename}")
        # ...
        # ...
        # ...
        # ...
        self.csvs_were_generated = True
    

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


    def generate_csvs(self, debug_console = False):
        """Function to process one gridcell folder."""

        start_time = time.perf_counter()
             
        CSV_DAILY_FILENAME = "daily_experiment.csv"
        CSV_AREA_FILENAME = "area_experiment.csv"

        self.gridcell_post_processing_folder_path.mkdir(parents=True, exist_ok=True)
        seen_dates = set()
        daily_header = None
        area_header = None
        processed = 0

        # Set processed "daily.csv" and "area.csv" filepaths
        daily_csv_filepath = self.gridcell_post_processing_folder_path / CSV_DAILY_FILENAME
        area_csv_filepath = self.gridcell_post_processing_folder_path / CSV_AREA_FILENAME

        # The outputs are generated in the specified folder, overwriting existing files.
        with daily_csv_filepath.open("w", newline="", encoding="utf-8") as daily_file, \
            area_csv_filepath.open("w", newline="", encoding="utf-8") as area_file:
            daily_writer = csv.writer(daily_file)
            area_writer = csv.writer(area_file)

            for path in self.pkzs_experiment_filenames:
                data = load(path)
                if "sind" not in data or "area" not in data:
                    raise ValueError(f"Missing 'sind' or 'area' in {path.name}")

                area = np.asarray(data["area"])
                if area.ndim != 2:
                    raise ValueError(f"Expected area to be a 2D array (PLS, days): {path.name}, {area.shape}")
                n_pls, n_days = area.shape
                start_index = int(data["sind"])
                dates = [self.TIME_ORIGIN + timedelta(days=start_index + i) for i in range(n_days)]
                selected = [i for i, current_date in enumerate(dates)
                            if self.START_YEAR <= current_date.year <= self.END_YEAR]
                if not selected:
                    continue

                selected_dates = [dates[i] for i in selected]
                overlap = seen_dates.intersection(selected_dates)
                if overlap:
                    raise ValueError(f"Duplicate date {min(overlap)} in {path.name}; check FIRST_SPIN")
                seen_dates.update(selected_dates)

                columns = self._get_daily_columns(data, n_days, selected)
                current_daily_header = ["date", "year", "spin"] + list(columns)
                current_area_header = ["date"] + [f"pls_{i:04d}" for i in range(n_pls)]

                if daily_header is None:
                    daily_header = current_daily_header
                    area_header = current_area_header
                    daily_writer.writerow(daily_header)
                    area_writer.writerow(area_header)
                elif current_daily_header != daily_header or current_area_header != area_header:
                    raise ValueError(f"Variable list or number of PLSs changed in {path.name}")

                for row, index in enumerate(selected):
                    current_date = selected_dates[row]
                    daily_writer.writerow([current_date.isoformat(), current_date.year, path.name]
                                        + [values[row] for values in columns.values()])
                    area_writer.writerow([current_date.isoformat()] + area[:, index].tolist())

                processed += 1
                # print(f"Reading {path.name} | {selected_dates[0]} to {selected_dates[-1]}...", flush=True)

        if processed == 0:
            # Avoid keeping empty files when the selected date range contains no data.
            daily_csv_filepath.unlink(missing_ok=True)
            area_csv_filepath.unlink(missing_ok=True)
            raise SystemExit("No data found within the requested years")

        if debug_console:
            end_time = time.perf_counter()
            print(f"\n{processed} spin files were processed! Processing time = {end_time - start_time:.4f} seconds!")
            print(f"CSV files were saved in: {self.gridcell_post_processing_folder_path.resolve()}")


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
        self._all_csvs_were_generated = False

        print(f"Using {self.num_workers} CPUs to process.")
    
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

        # In case user are opening outputs again, check if csvs were already generated
        self._check_if_all_csvs_were_generated()


    def _check_pkzs_columns(self):
        # Get first gridcell folder column names
        first_gridcell_folder = self.gridcells[0]
        grd_out_folder = gridcell_output_folder(self.output_folder_path / first_gridcell_folder)
        first_gridcell_column_names = np.asarray(grd_out_folder.pkzs_column_names)

        # For the other gridcell folders, check if columns names match
        for gridcell_folder in self.gridcells[1:]:
            grd_out_folder = gridcell_output_folder(self.output_folder_path / gridcell_folder)
            gridcell_column_names = np.asarray(grd_out_folder.pkzs_column_names)

            if not np.array_equal(first_gridcell_column_names, gridcell_column_names):
                raise ValueError(
                    f"Column names in gridcell '{gridcell_folder}' differ from the first gridcell '{first_gridcell_folder}'"
                )

        # At this point, all gridcells pkzs column names are equal! So set self.pkzs_column_names
        # ... with first_gridcell_column_names
        self.pkzs_column_names = first_gridcell_column_names
        
        return True


    def _check_if_all_csvs_were_generated(self):
        for gridcell_folder in self.gridcells:
            grd_output = gridcell_output_folder(self.output_folder_path / gridcell_folder)
            if not grd_output.csvs_were_generated:
                return False

        self._all_csvs_were_generated = True
        return True


    def _check_estimated_time_and_space_with_user(self, estimated_size_bytes, estimated_time_s):
        estimated_size_GB = estimated_size_bytes / (1024**3)
        estimated_time_min = estimated_time_s / 60

        # _get_storage_available_space_in_bytes
        # Check storage available space
        total, used, disk_available_space = shutil.disk_usage(os.path.abspath(os.sep))
        # total_gb     = total     / (1024 ** 3)
        # used_gb      = used      / (1024 ** 3)
        disk_available_space_GB = disk_available_space / (1024**3)
        # if print:
        #     print(f"Unidade analisada: {raiz}")
        #     print(f"Total: {total_gb:.2f} GB")
        #     print(f"Usado: {used_gb:.2f} GB")
        #     print(f"Livre: {available_gb:.2f} GB")
        
        # Check if estimated total size is greater than available disk space
        if (estimated_size_bytes > disk_available_space):
            raise ValueError(f"Total estimated size for all CSV files ({estimated_size_GB:.2f}GB) are greater than the available disk space ({disk_available_space_GB}GB)!")

        # Check if user wants to continue
        while True:
            i = input(f"Total estimated size is {estimated_size_GB:.2f} GB and the estimated time is {estimated_time_min:.2f} min. Do you want to continue? (y/n): ")
            if i == 'y':
                return True
            elif i == 'n':
                return False
            else:
                pass


    def generate_csvs_for_gridcell_folder(self, gridcell_folder):
        grd_output = gridcell_output_folder(self.output_folder_path / gridcell_folder)
        grd_output.generate_csvs()


    def generate_csvs_from_all_gridcells(self):
        # Compute total estimated size
        ESTIMATED_SIZE_FOR_DAILY_CSV_IN_BYTES = 17887656
        ESTIMATED_SIZE_FOR_AREA_CSV_IN_BYTES  = 637657983
        ESTIMATED_TIME_TO_GENERATE_CSVS_FOR_ONE_GRIDCELL_IN_S = 14.5
        
        # Estimated size and time for all gridcells
        estimated_size_for_all_gridcells_in_bytes = (ESTIMATED_SIZE_FOR_DAILY_CSV_IN_BYTES + ESTIMATED_SIZE_FOR_AREA_CSV_IN_BYTES) * len(self.gridcells)
        estimated_time_for_all_gridcells_in_s = ESTIMATED_TIME_TO_GENERATE_CSVS_FOR_ONE_GRIDCELL_IN_S * len(self.gridcells)

        # Check if user wants to continue
        if not self._check_estimated_time_and_space_with_user(estimated_size_for_all_gridcells_in_bytes, estimated_time_for_all_gridcells_in_s):
            return False

        # Parallel processing for all grids
        def process_gridcell(gridcell_folder):
            tqdm.write(f"Processing {gridcell_folder}...")
            grd_output = gridcell_output_folder(self.output_folder_path / gridcell_folder)
            grd_output.generate_csvs(debug_console = False)

        with ThreadPoolExecutor(max_workers = self.num_workers) as executor:
            futuros = {executor.submit(process_gridcell, gc): gc for gc in self.gridcells}
            with tqdm(total=len(self.gridcells), desc="Gridcells CSVs", unit="files") as pbar:
                for futuro in as_completed(futuros):
                    gc = futuros[futuro]
                    try:
                        res = futuro.result()
                    except Exception as e:
                        tqdm.write(f"ERRO no gridcell {gc.gridcell_id}: {e}")
                    pbar.update(1)

        # After creating all csvs, check if they were generated
        self._check_if_all_csvs_were_generated()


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
        


if __name__ == "__main__":
    out = CAETEOutputs("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws")

    print(out.gridcells)
    print(out.output_folder_path)
    print(out.pkzs_column_names)

    # out.generate_csvs_for_gridcell_folder("gridcell186-239")

    # out.generate_csvs_from_all_gridcells()

    a = 1