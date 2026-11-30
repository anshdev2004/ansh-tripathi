"""Run with python test_checker.py PATH_TO_PACK. Never changes the original pack."""
import csv, pathlib, shutil, subprocess, sys, tempfile
import pandas as pd
checker = pathlib.Path(__file__).with_name('check.py').resolve()
source = pathlib.Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    root = pathlib.Path(tmp)
    pack = root / 'pack'
    shutil.copytree(source, pack)
    def run():
        subprocess.run([sys.executable, str(checker), str(pack)], cwd=root, check=True)
        with (root/'flags.csv').open() as f:
            reader = csv.DictReader(f)
            assert reader.fieldnames == ['station_id','channel','start_utc','end_utc','issue','action','note']
            return list(reader)
    baseline = run()
    assert baseline == run(), 'Non-reproducible output'
    path = sorted((pack/'data').glob('*.csv'))[0]
    sid = path.stem
    df = pd.read_csv(path)
    df.loc[100,'temp_c'] = float('nan')
    df = df.drop(index=[200,201])
    df.to_csv(path,index=False)
    flags = run()
    assert any(f['station_id']==sid and f['issue']=='missing sensor reading' and f['channel']=='temp_c' for f in flags)
    assert any(f['station_id']==sid and 'data gap' in f['issue'] for f in flags)
    print('PASS: schema, reproducibility, missing sensor value, two missing rows')
    gps = pack/'gps'/f'{sid}.nmea'
    if gps.exists(): gps.unlink()
    run()
    print('PASS: execution without one GPS file')
