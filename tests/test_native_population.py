"""Protect official source grain, suppression and full-month coverage."""
import io
import sys
import zipfile
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from seoul_citydata.native_population import HEADER, import_archive

def archive(tmp_path, rows):
    stream=io.BytesIO()
    body=','.join(HEADER)+'\n'+'\n'.join(';'.join(row) for row in rows)+'\n'
    with zipfile.ZipFile(stream,'w') as z:z.writestr('250_LOCAL_RESD_ADMDONG_20260930.csv',body.encode('cp949'))
    file=tmp_path/'official.zip';file.write_bytes(stream.getvalue());return file

def row(code='11110515', total='28.00'):
    return ['20260930','23',code,total]+['1.00']*28

def quoted(values):
    return [f'"{v}"' for v in values]

def test_mixed_per_file_delimiters_are_detected(tmp_path):
    # 2026-10 official archive: most days ';', days 10/11/13/14 ',' with quoted, unpadded codes.
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:
        for day,delimiter in [(29,';'),(30,',')]:
            lines=[','.join(HEADER)]
            for hour in range(24):
                values=row();values[:2]=[f'202610{day}',f'{hour:02d}']
                if delimiter==',': values[2]='11110515'
                lines.append(delimiter.join(quoted(values)))
            z.writestr(f'250_LOCAL_RESD_ADMDONG_202610{day}.csv',('\n'.join(lines)+'\n').encode('cp949'))
    file=tmp_path/'mixed.zip';file.write_bytes(stream.getvalue())
    result=import_archive(file,'202610',strict_month=False)
    assert result['validation']['rows_checked']==48
    assert result['validation']['date_hours']==48
    assert result['reference_date']=='20261030' and result['reference_hour']=='23'
    assert result['dong_count']==1 and result['total_population_exact']=='28.00'

def test_semicolon_row_is_not_read_as_a_single_comma_field(tmp_path):
    values=row()
    assert len([v for v in values])==32
    body=','.join(HEADER)+'\n'+';'.join(values)+'\n'
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:z.writestr('250_LOCAL_RESD_ADMDONG_20260930.csv',body.encode('cp949'))
    file=tmp_path/'semicolon.zip';file.write_bytes(stream.getvalue())
    assert import_archive(file,'202609',strict_month=False)['dong_count']==1

def test_unknown_row_delimiter_is_rejected(tmp_path):
    body=','.join(HEADER)+'\n'+'|'.join(row())+'\n'
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:z.writestr('250_LOCAL_RESD_ADMDONG_20260930.csv',body.encode('cp949'))
    file=tmp_path/'broken.zip';file.write_bytes(stream.getvalue())
    with pytest.raises(ValueError,match='row width changed'):import_archive(file,'202609',strict_month=False)

def test_suppressed_age_is_preserved_and_never_a_zero_or_rate(tmp_path):
    values=row();values[4]='*'
    result=import_archive(archive(tmp_path,[values]),'202609',strict_month=False)
    assert result['total_population_exact']=='28.00'
    assert result['rows'][0][HEADER[4]]=='*'
    assert result['validation']['selected_masked_cells']==1
    assert result['validation']['age_sex_rates'] is None
    assert result['reference_date']=='20260930' and result['reference_hour']=='23'

def test_duplicate_source_key_cannot_inflate_population(tmp_path):
    with pytest.raises(ValueError,match='Duplicate'):import_archive(archive(tmp_path,[row(),row()]),'202609',strict_month=False)

@pytest.mark.parametrize('value',['*','NaN','Infinity','-1'])
def test_invalid_or_suppressed_total_cannot_be_summed(tmp_path,value):
    with pytest.raises(ValueError):import_archive(archive(tmp_path,[row(total=value)]),'202609',strict_month=False)

def test_partial_month_cannot_be_called_complete(tmp_path):
    with pytest.raises(ValueError,match='Incomplete month'):import_archive(archive(tmp_path,[row()]),'202609')

def test_unmasked_parts_must_equal_source_total(tmp_path):
    with pytest.raises(ValueError,match='do not match total'):import_archive(archive(tmp_path,[row(total='99')]),'202609',strict_month=False)

def test_cli_csv_has_one_record_per_line_and_keeps_exact_values(tmp_path, monkeypatch):
    import importlib.util
    file=tmp_path/'month.zip'
    with zipfile.ZipFile(file,'w') as z:
        for day in range(1,31):
            lines=[','.join(HEADER)]
            for hour in range(24):
                values=row();values[:2]=[f'202609{day:02d}',f'{hour:02d}'];lines.append(';'.join(values))
            z.writestr(f'250_LOCAL_RESD_ADMDONG_202609{day:02d}.csv', ('\n'.join(lines)+'\n').encode('cp949'))
    source=Path(__file__).resolve().parents[1]/'scripts/import_native_population.py'
    spec=importlib.util.spec_from_file_location('native_cli',source);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    out=tmp_path/'published'
    monkeypatch.setattr(sys,'argv',['importer',str(file),'--month','202609','--collected-at','2026-10-26T14:00:00+00:00','--output-dir',str(out)])
    module.main()
    data=(out/'native-population-202609.csv').read_bytes()
    assert b'\r' not in data
    assert len(data.decode('utf-8-sig').splitlines())==2
    assert '28.00' in data.decode('utf-8-sig')
