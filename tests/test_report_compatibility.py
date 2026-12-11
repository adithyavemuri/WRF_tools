"""Older report calls remain usable; synthetic fixtures are not physics validation."""
import inspect
import json

import numpy as np
import pytest
import xarray as xr

from wrf_tools import reporting
from wrf_tools.cli import build_parser
from wrf_tools.hindcast import create_hindcast_report


def test_existing_report_signatures_keep_positional_arguments_and_defaults():
    # Original report-writer calls, including positional paths, remain valid.
    for writer in (reporting.write_json_report, reporting.write_html_report,
                   reporting.write_pdf_report):
        signature = inspect.signature(writer)
        signature.bind({}, "report.out")
        assert list(signature.parameters)[:2] == ["report", "path"]
    for writer in (reporting.write_html_report, reporting.write_pdf_report):
        parameters = inspect.signature(writer).parameters
        assert parameters["title"].default == "WRF Tools case report"
        assert parameters["figures"].default == ()
    signature = inspect.signature(create_hindcast_report)
    signature.bind("run", "report")
    assert list(signature.parameters)[:2] == ["run_directory", "output_directory"]
    for name, default in dict(domain="d01", latitude=None, longitude=None,
                              configuration=None, tke_variable=None,
                              diagnostic_groups="all", diagnostic_options=None,
                              report_domains=None, turbine_layout=None,
                              farm_diagnostics=None).items():
        parameter = signature.parameters[name]
        assert parameter.kind == inspect.Parameter.KEYWORD_ONLY
        assert parameter.default == default


def test_shared_plotting_functions_still_accept_v05_calls():
    from wrf_tools.diagnostic_groups import run_diagnostic_groups
    from wrf_tools.turbulence import save_tke_diagnostics
    from wrf_tools.visualization import save_wind_overview
    for function, defaults in (
        (run_diagnostic_groups, dict(domain="d01", groups="all", options=None)),
        (save_tke_diagnostics, dict(source=None, top=2000, sources=(), formats=("png", "pdf", "svg"))),
        (save_wind_overview, dict(sources=(), formats=("png", "pdf", "svg"))),
    ):
        signature = inspect.signature(function)
        signature.bind(object(), object(), "output", **defaults)
        for name, value in defaults.items():
            assert signature.parameters[name].default == value
        assert signature.parameters["turbine_layout"].default is None
        assert signature.parameters["turbine_label"].default == "Turbine locations (context only)"


@pytest.mark.parametrize("options,expected", [
    ([], dict(domain="d01", latitude=None, longitude=None)),
    (["--domain", "d02", "--latitude", "52", "--longitude", "4"],
     dict(domain="d02", latitude=52., longitude=4.)),
])
def test_existing_cli_calls_do_not_require_new_wind_farm_options(monkeypatch, options, expected):
    observed = {}
    def report(run_directory, output_directory, **kwargs):
        observed.update(run=run_directory, output=output_directory, **kwargs)
        return {}
    monkeypatch.setattr("wrf_tools.hindcast.create_hindcast_report", report)
    args = build_parser().parse_args(["hindcast-report", "run", "report", *options])
    assert args.handler(args) == 0
    assert observed["run"] == "run" and observed["output"] == "report"
    assert all(observed[key] == value for key, value in expected.items())
    assert observed["diagnostic_groups"] == "all"
    assert observed["report_domains"] is None
    assert observed["tke_variable"] is None
    assert observed["turbine_layout"] is None and observed["farm_diagnostics"] is None
    assert observed["configuration"] == {}


def test_existing_plain_report_dictionary_needs_no_wind_farm_keys(tmp_path):
    pytest.importorskip("reportlab")
    report = {"statistics": {"mean_speed": 7.5}, "inputs": ["wrfout_d01_test"]}
    original = json.loads(json.dumps(report))
    assert reporting.write_json_report(report, tmp_path/"report.json") == tmp_path/"report.json"
    assert json.loads((tmp_path/"report.json").read_text()) == report
    assert reporting.write_html_report(report, tmp_path/"report.html").is_file()
    assert reporting.write_pdf_report(report, tmp_path/"report.pdf").stat().st_size > 1000
    assert report == original


@pytest.mark.parametrize("flag,label", [(None, "Activation not established"),
                                         (1, "Fitch active"), (2, "MAV active")])
def test_two_argument_report_call_retains_all_domains_and_output_contract(tmp_path, monkeypatch, flag, label):
    for module in ("cartopy", "reportlab", "netCDF4"):
        pytest.importorskip(module)
    import reportlab.platypus
    captions = []
    paragraph = reportlab.platypus.Paragraph
    def capture(text, *args, **kwargs):
        if text.startswith("First, peak-power"):
            captions.append(text)
        return paragraph(text, *args, **kwargs)
    monkeypatch.setattr(reportlab.platypus, "Paragraph", capture)
    monkeypatch.setattr("wrf_tools.hindcast.add_cached_features", lambda ax: False)
    # Minimal saved surface output, no Forge installation or companion metadata.
    dims = ("Time", "south_north", "west_east")
    for domain_id in (1, 2):
        ds = xr.Dataset({
            "Times": ("Time", np.array(["2025-01-10_00:00:00", "2025-01-10_01:00:00"], dtype="S19")),
            "XLAT": (dims, np.broadcast_to([[52., 52.], [52.1, 52.1]], (2, 2, 2))),
            "XLONG": (dims, np.broadcast_to([[4., 4.1], [4., 4.1]], (2, 2, 2))),
            "T2": (dims, np.full((2, 2, 2), 280.)),
            "HGT": (dims, np.zeros((2, 2, 2))),
        }, attrs={"GRID_ID": domain_id, "DX": 3000., "DY": 3000., "MAP_PROJ": 1})
        if flag is not None:
            ds.attrs["WINDFARM_OPT"] = flag
            ds["POWER"] = xr.DataArray(np.full((2, 2, 2), domain_id*1e6), dims=dims, attrs={"units": "W"})
        ds.to_netcdf(tmp_path/f"wrfout_d{domain_id:02d}_2025-01-10_00_00_00")
    paths = create_hindcast_report(tmp_path, tmp_path/"report")
    assert set(paths) == {"summary", "html", "pdf"}
    assert {key: path.name for key, path in paths.items()} == {
        "summary": "hindcast-summary.json", "html": "hindcast-report.html", "pdf": "hindcast-report.pdf"}
    assert all(path.is_file() for path in paths.values())
    summary = json.loads(paths["summary"].read_text())
    assert summary["overview"]["analysis_domain"] == "d01"
    assert list(summary["domains"]) == ["d01", "d02"]
    for domain_id in (1, 2):
        record = summary["domains"][f"d{domain_id:02d}"]
        assert record["surface_statistics"]["T2"]["mean"] == 280.
        assert record["wind_farms"]["activation"] == label
        if flag is not None:
            assert record["wind_farms"]["fleet_power_mw"] == [4.*domain_id]*2
    if flag is None:
        assert "wind_farms" not in summary
        assert not captions
    else:
        assert len(captions) == 1
        assert ("mav2022" in captions[0]) == (flag == 2)
        references = summary["scientific_methods"]["references"]
        assert ("mav2022" in references) == (flag == 2)
        assert ("jensen2022" in references) == (flag == 2)
        model = "Fitch/MAV" if flag == 2 else "Fitch"
        assert summary["scientific_methods"]["definitions"]["wind_farm_power"].startswith(f"WRF {model} POWER")
