"""Run: PYTHONPATH=worker python tests/bench_library_search.py."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from formabox.local_index import MAX_FILES, search_library_files


def main():
    for count in (10_000, 50_000):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for i in range(count):
                folder = root / f'{i // 500:03d}'
                folder.mkdir(exist_ok=True)
                (folder / f'{"needle" if i % 500 == 0 else "entry"}-{i:05d}.txt').touch()
            request = {'paths': [str(root)], 'name': 'needle', 'extension': 'txt'}
            timings = []
            for run in range(8):
                start = perf_counter()
                result = search_library_files(request)
                if run:
                    timings.append(1000 * (perf_counter() - start))
                assert len(result["matches"]) == min(count, MAX_FILES) // 500
                assert result['scanned'] == min(count, MAX_FILES)
                assert result['limited'] == (count > MAX_FILES)
            print(f'{count} files: median metadata search {median(timings):.2f}ms, '
                  f'scanned {result["scanned"]}, hits {len(result["matches"])}, limited={result["limited"]}')


if __name__ == '__main__':
    main()
