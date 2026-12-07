from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from .coupling.openfast import read_bts
from .io import discover_wrfout, open_wrf, open_wrf_sequence, validate_wrf_dataset


def _discover(args: argparse.Namespace) -> int:
    files = discover_wrfout(args.directory, domain=args.domain, recursive=args.recursive)
    for path in files:
        print(path)
    return 0


def _inspect(args: argparse.Namespace) -> int:
    with open_wrf(args.path) as dataset:
        summary = {
            "path": str(Path(args.path).resolve()),
            "dimensions": dict(dataset.sizes),
            "variables": sorted(dataset.data_vars),
            "attributes": dict(dataset.attrs),
        }
    print(json.dumps(summary, indent=2, default=str))
    return 0


def _bts_info(args: argparse.Namespace) -> int:
    field = read_bts(args.path)
    summary = {
        "path": str(Path(args.path).resolve()),
        "shape": list(field.velocity.shape),
        "dy": field.dy,
        "dz": field.dz,
        "dt": field.dt,
        "hub_height": field.hub_height,
        "bottom_height": field.bottom_height,
        "mean_speed": field.mean_speed,
        "description": field.description,
    }
    print(json.dumps(summary, indent=2))
    return 0

def _validate(args: argparse.Namespace) -> int:
    with open_wrf(args.path) as dataset:
        validate_wrf_dataset(dataset)
    print(f"valid: {Path(args.path).resolve()}")
    return 0

def _concat(args: argparse.Namespace) -> int:
    with open_wrf_sequence(args.paths) as dataset:
        dataset.to_netcdf(args.output)
    print(Path(args.output).resolve())
    return 0

def _bts_compare(args: argparse.Namespace) -> int:
    import numpy as np
    first, second = read_bts(args.first), read_bts(args.second)
    if first.velocity.shape != second.velocity.shape:
        raise ValueError(f"BTS shapes differ: {first.velocity.shape} and {second.velocity.shape}")
    report = {"shape": first.velocity.shape, "maximum_absolute_error": float(np.max(np.abs(first.velocity-second.velocity))), "rmse": float(np.sqrt(np.mean((first.velocity-second.velocity)**2)))}
    print(json.dumps(report, indent=2))
    return 0

def _extract(args: argparse.Namespace) -> int:
    from .extract import point
    with open_wrf(args.path) as dataset:
        result=point(dataset,args.latitude,args.longitude,variables=args.variables,time=args.time,destagger_native=args.destagger)
        result.to_netcdf(args.output)
    print(Path(args.output).resolve()); return 0

def _filter(args: argparse.Namespace) -> int:
    import numpy as np
    from .filters import butterworth_spatial
    values=np.load(args.input); result=butterworth_spatial(values,dx=args.dx,dy=args.dy,cutoff_wavelength=args.cutoff,order=args.order,kind=args.kind)
    np.save(args.output,result); print(Path(args.output).resolve()); return 0

def _spectra(args: argparse.Namespace) -> int:
    import numpy as np
    from .spectra import power_spectrum
    values=np.load(args.input); frequency,power=power_spectrum(values,spacing=args.spacing,axis=args.axis)
    np.savez(args.output,frequency=frequency,power=power); print(Path(args.output).resolve()); return 0

def _report(args: argparse.Namespace) -> int:
    from .reporting import dataset_summary,write_json_report
    with open_wrf(args.path) as dataset: report=dataset_summary(dataset)
    print(write_json_report(report,args.output).resolve()); return 0


def _hindcast_report(args: argparse.Namespace) -> int:
    import hashlib
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib
    from .hindcast import create_hindcast_report
    configuration = {}
    turbine_layout = args.turbine_layout
    for label, value in (
        ("case_configuration", args.configuration),
        ("case_manifest", args.case_manifest),
        ("build_manifest", args.build_manifest),
        ("workflow_state", args.workflow_state),
    ):
        if value:
            path = Path(value).expanduser().resolve()
            configuration[label] = {
                "path": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            if label == "case_configuration":
                with path.open("rb") as handle:
                    parsed = tomllib.load(handle)
                configuration[label]["data"] = {
                    key: parsed.get(key, {}) for key in ("case", "analysis", "namelist")
                }
                configuration[label]["data"]["data_selection"] = {
                    key: parsed["data_selection"][key] for key in (
                        "original_position_records", "included_positions", "excluded_positions",
                        "manufacturer_curves", "historical_fleet_verified", "curve_method",
                        "height_convention", "height_assumptions", "scope",
                    ) if key in parsed.get("data_selection", {})
                }
                farms = parsed.get("wind_farms", {})
                if turbine_layout is None and farms.get("enabled") and farms.get("layout_csv"):
                    turbine_layout = Path(farms["layout_csv"]).expanduser()
                    if not turbine_layout.is_absolute():
                        turbine_layout = path.parent / turbine_layout
            elif label == "case_manifest":
                parsed = json.loads(path.read_text())
                configuration[label]["data"] = {
                    "profiles": parsed.get("profiles", {}),
                    "domain": parsed.get("domain", {}),
                    "effective_namelist": parsed.get("effective_namelist", {}),
                }
            elif label == "workflow_state":
                configuration[label]["data"] = json.loads(path.read_text())
    paths = create_hindcast_report(
        args.run_directory,
        args.output_directory,
        domain=args.domain,
        latitude=args.latitude,
        longitude=args.longitude,
        configuration=configuration,
        tke_variable=args.tke_variable,
        diagnostic_groups=args.diagnostics,
        diagnostic_options=_read_diagnostic_options(args.diagnostics_config),
        report_domains=args.report_domains,
        turbine_layout=turbine_layout,
        farm_diagnostics=args.farm_diagnostics,
    )
    print(json.dumps({name: str(path) for name, path in paths.items()}, indent=2))
    return 0

def _ensemble_report(args: argparse.Namespace) -> int:
    from .ensemble import create_ensemble_report
    members = {}
    for value in args.member:
        name, separator, directory = value.partition("=")
        if not separator or not name.strip() or not directory or name in members:
            raise ValueError("Use unique --member NAME=WRF_DIRECTORY entries")
        members[name] = directory
    paths = create_ensemble_report(members, args.output_directory,
        report_domains=args.report_domains, contour_member=args.contour_member,
        variables=args.variables.split(",") if args.variables else None,
        latitude=args.latitude, longitude=args.longitude)
    print(json.dumps({name: str(path) for name, path in paths.items()}, indent=2))
    return 0


def _openfast_info(args: argparse.Namespace) -> int:
    from .openfast import read_ascii_output,read_binary_output
    dataset=read_binary_output(args.path) if Path(args.path).suffix.lower() in {".outb",".bin"} else read_ascii_output(args.path)
    print(json.dumps({"dimensions":dict(dataset.sizes),"channels":sorted(dataset.data_vars),"attributes":dict(dataset.attrs)},indent=2,default=str)); return 0


def _doctor(args: argparse.Namespace) -> int:
    from .doctor import environment_report, print_environment_report
    if args.json:
        print(json.dumps(environment_report(), indent=2))
        return 0
    return 0 if print_environment_report(include_optional=not args.core_only) else 1


def _setup_maps(args: argparse.Namespace) -> int:
    from .maps import setup_map_data
    paths = setup_map_data(resolution=args.resolution)
    print(json.dumps({"resolution": args.resolution, "files": [str(path) for path in paths]}, indent=2))
    return 0


def _animate_wind(args: argparse.Namespace) -> int:
    from .animations import create_wind_animation
    paths = create_wind_animation(args.run_directory, args.output_directory,
        domain=args.domain, fps=args.fps, stride=args.stride,
        maximum_frames=args.maximum_frames, limits=args.limits, movie_format=args.format)
    print(json.dumps({key: str(path) for key, path in paths.items()}, indent=2))
    return 0


def _read_diagnostic_options(path):
    if not path:
        return {}
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib
    with Path(path).open("rb") as handle:
        return tomllib.load(handle).get("diagnostics", {})


def _capabilities(args):
    from .capabilities import capability_catalog, write_capability_guide
    catalog=capability_catalog()
    if args.markdown:
        print(write_capability_guide(args.markdown)); return 0
    if args.identity:
        if args.identity not in catalog:
            raise ValueError("Unknown capability; omit the name to list all")
        print(json.dumps(catalog[args.identity],indent=2))
    else:
        for item in catalog.values():
            print(f"{item['id']} — {item['documentation'].splitlines()[0]}")
    return 0


def _run_recipe(args):
    from .recipes import run_recipe
    print(run_recipe(args.recipe,args.output,force=args.force)); return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wrf-tools", description="General WRF workflow utilities")
    subparsers = parser.add_subparsers(dest="command", required=True)
    catalog = subparsers.add_parser("capabilities", help="list every public callable and inspect its inputs")
    catalog.add_argument("identity",nargs="?")
    catalog.add_argument("--markdown",help="write the complete API guide")
    catalog.set_defaults(handler=_capabilities)
    recipe = subparsers.add_parser("run-recipe",help="execute an editable TOML chain of package functions")
    recipe.add_argument("recipe")
    recipe.add_argument("--output",required=True)
    recipe.add_argument("--force",action="store_true",help="allow reuse of an existing recipe output folder")
    recipe.set_defaults(handler=_run_recipe)

    discover = subparsers.add_parser("discover", help="discover wrfout files")
    discover.add_argument("directory")
    discover.add_argument("--domain")
    discover.add_argument("--recursive", action="store_true")
    discover.set_defaults(handler=_discover)

    inspect = subparsers.add_parser("inspect", help="inspect a WRF NetCDF file")
    inspect.add_argument("path")
    inspect.set_defaults(handler=_inspect)

    validate = subparsers.add_parser("validate", help="validate a WRF NetCDF file")
    validate.add_argument("path")
    validate.set_defaults(handler=_validate)

    concat = subparsers.add_parser("concat", help="concatenate sequential files from one WRF domain")
    concat.add_argument("output")
    concat.add_argument("paths", nargs="+")
    concat.set_defaults(handler=_concat)

    bts = subparsers.add_parser("bts-info", help="inspect a TurbSim/OpenFAST BTS file")
    bts.add_argument("path")
    bts.set_defaults(handler=_bts_info)
    compare = subparsers.add_parser("bts-compare", help="compare two BTS fields")
    compare.add_argument("first"); compare.add_argument("second")
    compare.set_defaults(handler=_bts_compare)

    extract = subparsers.add_parser("extract", help="extract variables at the nearest geographic point")
    extract.add_argument("path"); extract.add_argument("output"); extract.add_argument("latitude",type=float); extract.add_argument("longitude",type=float); extract.add_argument("variables",nargs="+"); extract.add_argument("--time",type=int)
    extract.add_argument("--destagger", action="store_true", help="average WRF staggered variables onto the mass grid before extraction")
    extract.set_defaults(handler=_extract)

    filtering = subparsers.add_parser("filter", help="Butterworth-filter a NumPy array")
    filtering.add_argument("input"); filtering.add_argument("output"); filtering.add_argument("--dx",type=float,required=True); filtering.add_argument("--dy",type=float); filtering.add_argument("--cutoff",type=float,required=True); filtering.add_argument("--order",type=int,default=2); filtering.add_argument("--kind",choices=("lowpass","highpass"),default="lowpass")
    filtering.set_defaults(handler=_filter)

    spectra = subparsers.add_parser("spectra", help="calculate a periodogram from a NumPy array")
    spectra.add_argument("input"); spectra.add_argument("output"); spectra.add_argument("--spacing",type=float,default=1.0); spectra.add_argument("--axis",type=int,default=-1)
    spectra.set_defaults(handler=_spectra)

    report = subparsers.add_parser("report", help="write a JSON WRF dataset report")
    report.add_argument("path"); report.add_argument("output"); report.set_defaults(handler=_report)

    hindcast = subparsers.add_parser("hindcast-report", help="create a focused PDF report from a WRF output sequence")
    hindcast.add_argument("run_directory")
    hindcast.add_argument("output_directory")
    hindcast.add_argument("--domain", default="d01")
    hindcast.add_argument("--report-domains", nargs="+", help="only these domains; default retains all domains")
    hindcast.add_argument("--latitude", type=float)
    hindcast.add_argument("--longitude", type=float)
    hindcast.add_argument("--tke-variable", help="explicit model TKE source: QKE, TKE_PBL or TKE; default auto")
    hindcast.add_argument("--diagnostics",default="all",help="all (default), none, or comma-separated thermodynamics,wind_resource,flow_structure,spatial,spectral,turbulence")
    hindcast.add_argument("--diagnostics-config",help="editable TOML containing a [diagnostics] options table")
    hindcast.add_argument("--configuration")
    hindcast.add_argument("--case-manifest")
    hindcast.add_argument("--build-manifest")
    hindcast.add_argument("--workflow-state")
    hindcast.add_argument("--turbine-layout", help="CSV latitude/longitude positions; otherwise use enabled wind_farms.layout_csv in --configuration")
    hindcast.add_argument("--farm-diagnostics", help="validated companion farm-diagnostics.json and its three PNG figures")
    hindcast.set_defaults(handler=_hindcast_report)

    ensemble = subparsers.add_parser("ensemble-report", help="PDF/HTML with named members, equal-weight mean and selectable contour source")
    ensemble.add_argument("output_directory")
    ensemble.add_argument("--member", action="append", required=True, metavar="NAME=WRF_DIRECTORY")
    ensemble.add_argument("--report-domains", nargs="+", help="default: all domains present in every member")
    ensemble.add_argument("--contour-member", default="mean", help="mean (default) or a named member")
    ensemble.add_argument("--variables", help="comma-separated surface scalar names or wind_speed_10m,precipitation,model_tke_100m")
    ensemble.add_argument("--latitude", type=float)
    ensemble.add_argument("--longitude", type=float)
    ensemble.set_defaults(handler=_ensemble_report)

    animate = subparsers.add_parser("animate-wind", help="export a fixed-scale wind animation, PNG frames and methods manifest")
    animate.add_argument("run_directory")
    animate.add_argument("output_directory")
    animate.add_argument("--domain", default="d01")
    animate.add_argument("--fps", type=float, default=1.0, help="playback frames per second, not model output frequency")
    animate.add_argument("--stride", type=int, default=1, help="select every Nth actual history time")
    animate.add_argument("--maximum-frames", type=int)
    animate.add_argument("--limits", type=float, nargs=2, metavar=("MIN", "MAX"))
    animate.add_argument("--format", choices=("gif", "mp4"), default="gif")
    animate.set_defaults(handler=_animate_wind)

    openfast = subparsers.add_parser("openfast-info", help="inspect OpenFAST ASCII or binary output")
    openfast.add_argument("path"); openfast.set_defaults(handler=_openfast_info)

    doctor = subparsers.add_parser("doctor", help="check Python and optional dependencies")
    doctor.add_argument("--core-only", action="store_true", help="show only required dependencies")
    doctor.add_argument("--json", action="store_true", help="emit a machine-readable report")
    doctor.set_defaults(handler=_doctor)
    maps = subparsers.add_parser("setup-maps", help="explicitly download and cache Natural Earth map features")
    maps.add_argument("--resolution", choices=("110m", "50m", "10m"), default="50m")
    maps.set_defaults(handler=_setup_maps)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
