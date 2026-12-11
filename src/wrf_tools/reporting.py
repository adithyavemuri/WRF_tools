"""Machine-readable summaries for batch post-processing."""
from __future__ import annotations
from pathlib import Path
import json
import html

def _json_safe(value):
    import numpy as np
    if isinstance(value,dict): return {str(k):_json_safe(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)): return [_json_safe(v) for v in value]
    if isinstance(value,np.ndarray): return _json_safe(value.tolist())
    if isinstance(value,np.datetime64): return str(value)
    if isinstance(value,np.generic): return _json_safe(value.item())
    if isinstance(value,float): return value if np.isfinite(value) else None
    if isinstance(value,complex): return dict(real=_json_safe(value.real),imag=_json_safe(value.imag))
    if isinstance(value,(str,bool,int,type(None))): return value
    return str(value)

def dataset_summary(dataset):
    """List native dimensions, fields and metadata without physical interpretation."""
    return {"dimensions": dict(dataset.sizes), "variables": sorted(dataset.data_vars), "coordinates": sorted(dataset.coords), "attributes": dict(dataset.attrs)}

def write_json_report(report, path):
    """Write standard JSON; preserve numeric arrays/scalars and map nonfinite to null."""
    target = Path(path)
    target.write_text(json.dumps(_json_safe(report), indent=2, allow_nan=False), encoding="utf-8")
    return target

def comparison_report(model, observation, *, labels=None):
    """Summarize paired deterministic scores; count is input length, not valid pairs."""
    from .validation import comparison_summary
    report={"statistics":comparison_summary(model,observation),"count":int(len(model))}
    if labels is not None: report["labels"]=list(labels)
    return report

def provenance(*, inputs, configuration=None, software_version=None):
    """Record source filenames/configuration/version; does not invent checksums."""
    return {"inputs":[Path(item).name for item in inputs],"configuration":configuration or {},"software_version":software_version}

def write_html_report(report, path, *, title="WRF Tools case report", figures=()):
    """Render supplied summaries and relative figure links into an HTML report."""
    target=Path(path); sections=[]
    for heading,value in report.items():
        content=html.escape(json.dumps(value,indent=2,default=str))
        sections.append(f"<section><h2>{html.escape(str(heading).replace('_',' ').title())}</h2><pre>{content}</pre></section>")
    methods = report.get("scientific_methods", {})
    if methods:
        sections = [section for section in sections if "<h2>Scientific Methods</h2>" not in section]
        definitions = "".join(f"<dt>{html.escape(key.replace('_',' ').title())}</dt><dd>{html.escape(value)}</dd>" for key,value in methods.get("definitions",{}).items())
        references = "".join(f'<li>[{html.escape(key)}] <a href="{html.escape(value["url"],quote=True)}">{html.escape(value["title"])}</a></li>' for key,value in methods.get("references",{}).items())
        sections.append(f'<section><h2>Scientific methods and references</h2><p>{html.escape(methods.get("scope",""))}</p><dl>{definitions}</dl><ul>{references}</ul></section>')
    images="".join(f'<figure><img src="{html.escape(Path(item).name)}"><figcaption>{html.escape(Path(item).stem.replace("_"," ").title())}'+(' — map, marked section, physical-height site evolution and profiles. Methods and source filenames: matching JSON sidecar.' if Path(item).stem.endswith('_wind_overview') else '')+'</figcaption></figure>' for item in figures)
    document=f'''<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title><style>body{{font:15px Arial,sans-serif;max-width:1100px;margin:2rem auto;color:#17202a}}h1{{color:#154360}}h2{{border-bottom:2px solid #5dade2;padding-bottom:.3rem}}pre{{background:#f4f6f7;padding:1rem;white-space:pre-wrap}}figure{{margin:2rem 0}}img{{max-width:100%;height:auto}}figcaption{{font-weight:bold;text-align:center}}</style></head><body><h1>{html.escape(title)}</h1>{''.join(sections)}<h2>Figures</h2>{images}</body></html>'''
    target.write_text(document,encoding="utf-8"); return target

def write_pdf_report(report, path, *, title="WRF Tools case report", figures=()):
    """Create a paginated PDF report; requires the optional report dependency."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_LEFT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak, KeepTogether
    except ImportError as exc:
        raise ImportError("PDF reports require: pip install wrf-tools[report]") from exc
    target=Path(path); styles=getSampleStyleSheet(); navy=colors.HexColor("#12344D"); blue=colors.HexColor("#1976A3"); pale=colors.HexColor("#EAF2F7")
    styles["Title"].textColor=navy; styles["Title"].fontSize=25; styles["Title"].leading=30
    styles["Heading1"].textColor=navy; styles["Heading1"].spaceBefore=8; styles["Heading1"].spaceAfter=8
    styles["Heading2"].textColor=blue
    styles.add(ParagraphStyle(name="Subtitle",parent=styles["BodyText"],alignment=TA_CENTER,fontSize=12,leading=17,textColor=colors.HexColor("#456778")))
    styles.add(ParagraphStyle(name="FigureCaption",parent=styles["BodyText"],alignment=TA_CENTER,spaceAfter=10,fontSize=9,textColor=colors.HexColor("#34495E")))
    styles.add(ParagraphStyle(name="Callout",parent=styles["BodyText"],fontSize=9,leading=13,borderColor=blue,borderWidth=1,borderPadding=8,backColor=pale))
    cell_style=ParagraphStyle(name="ReportCell",parent=styles["BodyText"],fontSize=7,leading=9,wordWrap="CJK")
    header_style=ParagraphStyle(name="ReportHeader",parent=cell_style,textColor=colors.white,fontName="Helvetica-Bold")
    story=[]
    def simple_rows(value):
        if not isinstance(value,dict): return [["Value",str(value)]]
        rows=[]
        for key,item in value.items():
            if isinstance(item,(dict,list,tuple)):
                text=json.dumps(item,default=str)
                if len(text)>220: text=text[:217]+"..."
            else: text=str(item)
            rows.append([Paragraph(html.escape(str(key).replace("_"," ").title()),cell_style),Paragraph(html.escape(text),cell_style)])
        return rows
    def table_for(rows, widths=(7.2*cm,9.3*cm)):
        cooked=[[Paragraph("Parameter",header_style),Paragraph("Result",header_style)]]
        for key,value in rows:
            cooked.append([Paragraph(html.escape(str(key)),cell_style),Paragraph(html.escape(str(value)),cell_style)])
        table=Table(cooked,colWidths=list(widths),repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),navy),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),.3,colors.HexColor("#AAB7C4")),("VALIGN",(0,0),(-1,-1),"TOP"),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F3F7F9")]),("LEFTPADDING",(0,0),(-1,-1),6),("RIGHTPADDING",(0,0),(-1,-1),6),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
        return table
    def comparison_table(domains, rows):
        names=list(domains)
        cooked=[[Paragraph("Parameter",header_style)]+[Paragraph(name.upper(),header_style) for name in names]]
        for label,extractor in rows:
            cooked.append([Paragraph(html.escape(str(label)),cell_style)]+[Paragraph(html.escape(str(extractor(domains[name]))),cell_style) for name in names])
        widths=[6.5*cm]+[10*cm/len(names)]*len(names)
        table=Table(cooked,colWidths=widths,repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),navy),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),.3,colors.HexColor("#AAB7C4")),("VALIGN",(0,0),(-1,-1),"TOP"),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F3F7F9")]),("LEFTPADDING",(0,0),(-1,-1),5),("RIGHTPADDING",(0,0),(-1,-1),5),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
        return table

    if "domains" in report:
        overview=report.get("overview",{}); domains=report["domains"]
        story.extend([Spacer(1,1.4*cm),Paragraph(title,styles["Title"]),Spacer(1,.25*cm),Paragraph("Reproducible mesoscale hindcast and wind-resource screening",styles["Subtitle"]),Spacer(1,.8*cm)])
        story.append(table_for([
            ("Simulation period",f"{overview.get('start_time')} to {overview.get('end_time')} UTC"),
            ("Domains",overview.get("domain_count")),
            ("Primary analysis domain",overview.get("analysis_domain")),
            ("History files per domain",overview.get("file_count_per_domain")),
            ("Report scope","Meteorology, surface fluxes, precipitation, PBL and 10 m wind-resource screening"),
        ]))
        if report.get("wind_farms"):
            farms=report["wind_farms"]
            count=farms.get("layout",{}).get("turbine_count","Not supplied")
            status="; ".join(f"{name.upper()}: {record['wind_farms']['activation']}" for name,record in domains.items())
            story.extend([Spacer(1,.2*cm),Paragraph(html.escape(f"Wind farms: {count} supplied turbine positions. {status}."),styles["BodyText"])])
        story.extend([Spacer(1,.5*cm),Paragraph("Interpretation boundary",styles["Heading2"]),Paragraph("This technical report verifies model output and summarizes the simulated period. It is not a climatology, validation against observations, bankable wind-resource assessment, or substitute for physics sensitivity testing.",styles["Callout"])])
        layout=next((Path(item) for item in figures if Path(item).name=="domain_layout.png"),None)
        if layout:
            story.extend([Spacer(1,.5*cm),Image(str(layout),width=15.5*cm,height=11.4*cm),Paragraph("Figure 1. Computational-domain boundaries and nominal grid spacing. Small dots, when supplied, mark turbine locations; activation differs by domain.",styles["FigureCaption"])])
        story.extend([PageBreak(),Paragraph("Domain configuration comparison",styles["Title"]),Spacer(1,.3*cm)])
        temporal=overview.get("domain_time_steps_seconds",{})
        story.extend([Paragraph("Temporal configuration",styles["Heading1"]),table_for([
            ("Forcing interval",f"{overview['forcing_interval_seconds']} seconds" if overview.get("forcing_interval_seconds") is not None else "Not supplied; not inferred from history output"),
            ("WRF output interval",f"{overview.get('history_interval_minutes')} minutes"),
            ("Integration timestep",", ".join(f"{name.upper()}: {value:g} seconds" if value is not None else f"{name.upper()}: not supplied" for name,value in temporal.items())),
            ("Restart checkpoint interval",f"{overview.get('restart_interval_minutes')} minutes"),
            ("Resumed from",overview.get("resumed_from") or "Fresh initialization"),
        ])])
        grid_rows=[("Grid ID",lambda s:s["grid"].get("domain_id")),("Horizontal grid",lambda s:f"{s['grid'].get('west_east')} x {s['grid'].get('south_north')}"),("Spacing",lambda s:f"{s['grid'].get('dx_metres'):g} x {s['grid'].get('dy_metres'):g} m"),("Vertical levels",lambda s:s["grid"].get("vertical_levels")),("Output times",lambda s:s.get("sample_count",s["file_count"]))]
        story.extend([Spacer(1,.25*cm),Paragraph("Grid",styles["Heading1"]),comparison_table(domains,grid_rows)])
        physics_keys=list(next(iter(domains.values())).get("physics",{}))
        story.extend([Spacer(1,.35*cm),Paragraph("Physics suite",styles["Heading1"]),comparison_table(domains,[(key.replace("_"," ").upper(),lambda s,key=key:s.get("physics",{}).get(key)) for key in physics_keys])])
        if report.get("wind_farms"):
            story.append(comparison_table(domains,[("Wind-farm parameterization",lambda s:s.get("wind_farms",{}).get("activation"))]))
        wind_labels={"height_metres":"Diagnostic height (m)","mean_speed_m_s":"Mean wind speed (m s-1)","maximum_speed_m_s":"Maximum wind speed (m s-1)","p50_speed_m_s":"50th-percentile wind speed (m s-1)","p90_speed_m_s":"90th-percentile wind speed (m s-1)","p95_speed_m_s":"95th-percentile wind speed (m s-1)","mean_direction_degrees":"Mean direction FROM (degrees)","mean_air_density_kg_m3":"Mean air density (kg m-3)","mean_power_density_w_m2":"Mean wind-power density (W m-2)"}
        def wind_value(summary,key):
            value=summary.get("wind_resource",{}).get(key)
            return f"{value:.2f}" if value is not None else "unavailable"
        story.extend([PageBreak(),Paragraph("Domain results comparison",styles["Title"]),Paragraph("Wind-resource screening",styles["Heading1"]),comparison_table(domains,[(label,lambda s,key=key:wind_value(s,key)) for key,label in wind_labels.items()])])
        story.extend([Spacer(1,.2*cm),comparison_table(domains,[("Wind direction coordinates",lambda s:s.get("wind_resource",{}).get("direction_reference","unavailable"))]),Paragraph("Percentiles summarize sampled wind speed; they are not energy-yield exceedance P50/P90. Spatial means use unweighted grid cells.",styles["FigureCaption"])])
        vertical_rows=[("Shear fit layer",lambda s:f"{s.get('vertical_diagnostics',{}).get('shear_fit_layer_metres',[None,None])[0]}-{s.get('vertical_diagnostics',{}).get('shear_fit_layer_metres',[None,None])[1]} m"),("Mean shear exponent",lambda s:f"{s.get('vertical_diagnostics',{}).get('mean_shear_exponent'):.3f}" if s.get('vertical_diagnostics',{}).get('mean_shear_exponent') is not None else "unavailable")]
        story.extend([Spacer(1,.3*cm),Paragraph("Vertical-profile diagnostics",styles["Heading1"]),comparison_table(domains,vertical_rows)])
        story.extend([Spacer(1,.2*cm),comparison_table(domains,[
            ("Model TKE status",lambda s:s.get("turbulence",{}).get("status","unavailable")),
            ("Model TKE source",lambda s:s.get("turbulence",{}).get("source_variable") or "not in output"),
            ("Negative model TKE samples",lambda s:s.get("turbulence",{}).get("negative_count","not evaluated")),
        ])])
        for name,summary in domains.items():
            energy=summary.get("turbulence",{})
            if energy.get("status")=="unavailable":
                story.append(Paragraph(f"{name.upper()} TKE unavailable: {html.escape(energy.get('reason',''))}",styles["BodyText"]))
        variables=list(next(iter(domains.values())).get("surface_statistics",{}))
        metric_rows=[]
        for variable in variables:
            metric_rows.append((variable,lambda s,variable=variable:f"{s['surface_statistics'][variable]['mean']:.3g} {s['surface_statistics'][variable].get('units','')} (min {s['surface_statistics'][variable]['minimum']:.3g}; max {s['surface_statistics'][variable]['maximum']:.3g})"))
        story.extend([Spacer(1,.35*cm),Paragraph("Meteorological means and ranges",styles["Heading1"]),comparison_table(domains,metric_rows)])
        if any("precipitation" in summary for summary in domains.values()):
            story.extend([Spacer(1,.25*cm),Paragraph("Precipitation coverage",styles["Heading2"]),comparison_table(domains,[
                ("Period accumulation status",lambda s:s.get("precipitation",{}).get("status","unavailable")),
                ("Valid grid-cell fraction",lambda s:s.get("precipitation",{}).get("valid_cell_fraction","unavailable")),
                ("Cells with counter resets",lambda s:s.get("precipitation",{}).get("reset_cell_count","unavailable")),
                ("Cells with missing samples",lambda s:s.get("precipitation",{}).get("missing_cell_count","unavailable")),
            ]),Paragraph("Precipitation period totals exclude cells with any counter reset or missing sample. Bucket/restart resets are not reconstructed; partial coverage is not a whole-domain estimate.",styles["FigureCaption"])])
        qc_rows=[("QC status",lambda s:s["quality_control"].get("status")),("Errors",lambda s:s["quality_control"].get("error_count")),("Warnings",lambda s:s["quality_control"].get("warning_count"))]
        story.extend([Spacer(1,.35*cm),Paragraph("Quality-control overview",styles["Heading1"]),comparison_table(domains,qc_rows)])
        for domain,summary in domains.items():
            issues=summary.get("quality_control",{}).get("issues",[])
            if issues: story.extend([Paragraph(f"{domain.upper()} QC details",styles["Heading2"]),table_for([(f"{item.get('severity')} - {item.get('variable')}",item.get("message")) for item in issues])])
        connected_names=list(dict.fromkeys(name for summary in domains.values() for name in summary.get("connected_diagnostics",{})))
        if connected_names:
            rows=[(name.replace("_"," ").title(),lambda summary,name=name:summary.get("connected_diagnostics",{}).get(name,{}).get("status","unavailable")) for name in connected_names]
            story.extend([Spacer(1,.35*cm),Paragraph("Connected diagnostic groups",styles["Heading1"]),comparison_table(domains,rows)])
            for domain,summary in domains.items():
                for name,record in summary.get("connected_diagnostics",{}).items():
                    if record["status"]=="UNAVAILABLE":
                        story.append(Paragraph(html.escape(f"{domain.upper()} {name.replace('_',' ')}: {record.get('reason','')}"),styles["BodyText"]))
        if report.get("wind_farms"):
            farms=report["wind_farms"]
            story.extend([PageBreak(),Paragraph("Wind farms | locations and operation",styles["Title"]),
                Paragraph(html.escape(farms["interpretation"]),styles["BodyText"]),Spacer(1,.25*cm),
                comparison_table(domains,[
                    ("Parameterization",lambda s:s["wind_farms"]["activation"]),
                    ("Activation evidence",lambda s:s["wind_farms"]["flag_source"]),
                    ("Saved power",lambda s:s["wind_farms"]["power_status"])]),Spacer(1,.2*cm)])
            selection=farms.get("selection",{})
            if selection:
                story.extend([Paragraph("Inventory selection and scenario assumptions",styles["Heading2"]),
                    table_for([(key.replace("_"," ").capitalize(),value) for key,value in selection.items() if key!="height_assumptions"])])
            for name,record in domains.items():
                evidence=record["wind_farms"]
                if "fleet_power_mw" in evidence:
                    powers=evidence["fleet_power_mw"]
                    indices=list(dict.fromkeys([0,max(range(len(powers)),key=powers.__getitem__),len(powers)-1]))
                    story.extend([Paragraph(f"{name.upper()} | total generated power",styles["Heading2"]),table_for([
                        (record["timestamps"][i].replace("T"," ").replace("_"," ")+" UTC",f"{powers[i]:,.2f} MW | {evidence['powered_cells'][i]} powered cells")
                        for i in indices])])
            power_references = "fitch2012; wrf_fitch"
            if any(record["wind_farms"].get("windfarm_opt") == 2 for record in domains.values()):
                power_references += "; mav2022"
            story.extend([Spacer(1,.2*cm),Paragraph("First, peak-power and final saved samples are shown (duplicates omitted); complete series are in JSON. POWER is summed once over cells, not multiplied by area or turbine count. Initialization values can be zero. ["+power_references+"]",styles["FigureCaption"]),
                Paragraph(html.escape(farms["site_context"]),styles["Callout"])])
            means=farms.get("farm_averages")
            if means:
                rows=[(farm,f"{stats['turbines']} turbines | {stats['unique_cells']} unique model cells") for farm,stats in means["farms"].items()]
                story.extend([Spacer(1,.2*cm),KeepTogether([
                    Paragraph("Farm-footprint diagnostics | "+means["domain"].upper(),styles["Heading2"]),table_for(rows),
                    Paragraph(html.escape(means["scope"]),styles["BodyText"])])])
                captions={
                    "windfarm_offshore-map.png":"Final 100 m AGL wind speed and model TKE. Small coloured dots indicate turbine source positions, not resolved wakes.",
                    "windfarm_farm-timeseries.png":"Farm-average time series: area-weighted unique turbine-containing cells (DX DY / MAPFAC_M squared). Columns are interpolated to common AGL heights before averaging. Power cannot be assigned to individual farms sharing a grid cell; those curves are omitted rather than artificially apportioned.",
                    "windfarm_farm-profiles.png":"Final farm-average wind, model TKE and temperature profiles. MYNN QKE is divided by two; these are parameterized TKE, not resolved turbulent fluxes or total turbulence."}
                for figure in figures:
                    figure=Path(figure)
                    if figure.name in captions:
                        image=Image(str(figure)); image._restrictSize(17*cm,13*cm)
                        label="Turbine map" if figure.name=="windfarm_offshore-map.png" else figure.stem.removeprefix("windfarm_").replace("-"," ").title()
                        story.extend([PageBreak(),Paragraph("Wind farms | "+label,styles["Title"]),image,
                            Paragraph(captions[figure.name],styles["BodyText"]),Spacer(1,.2*cm),Paragraph(html.escape(means["scope"]),styles["FigureCaption"])])
        for domain,summary in domains.items():
            domain_figures=[Path(item) for item in figures if Path(item).name.startswith(f"{domain}_")]
            connected_figures=[item for item in domain_figures if item.name.startswith(f"{domain}_analysis_")]
            domain_figures=[item for item in domain_figures if item not in connected_figures]
            story.extend([PageBreak(),Paragraph(f"Domain {domain} figures",styles["Title"]),Paragraph(f"Grid ID {summary['grid'].get('domain_id')} | {summary['grid'].get('dx_metres'):g} m horizontal spacing",styles["Subtitle"])])
            tke_figure=next((item for item in domain_figures if item.stem.endswith("_tke_diagnostics")),None)
            if tke_figure:
                domain_figures.remove(tke_figure)
            overview=next((item for item in domain_figures if item.stem.endswith("_wind_overview")),None)
            if overview:
                image=Image(str(overview)); image._restrictSize(17.0*cm,12.0*cm)
                story.append(KeepTogether([image,Paragraph(
                    f"{domain.upper()} wind overview. A: final 10 m wind; orange line marks the section and white marker the analysis site. "
                    "B: horizontal wind speed on that native grid-row section, with model PBL height where available. "
                    "C: site evolution on physical AGL heights. D: selected profiles. Colours share one scale. "
                    "White regions have no supported data. Definitions and references appear in the methods appendix; "
                    "PNG/SVG and a JSON processing sidecar accompany this report.",styles["FigureCaption"])]))
                domain_figures.remove(overview)
                profiles=next((item for item in domain_figures if item.stem.endswith("_vertical_profiles")),None)
                if profiles:
                    image=Image(str(profiles)); image._restrictSize(16.5*cm,6.3*cm)
                    story.append(KeepTogether([image,Paragraph(
                        f"{domain.upper()} additional temperature and turbulence profiles. See axis labels for the available diagnostics.",
                        styles["FigureCaption"])]))
                    domain_figures.remove(profiles)
                if domain_figures:
                    story.extend([PageBreak(),Paragraph(f"Domain {domain} additional diagnostics",styles["Heading1"])])
            for row_start in range(0,len(domain_figures),2):
                cells=[]
                for index,figure in enumerate(domain_figures[row_start:row_start+2],row_start+1):
                    image=Image(str(figure)); image._restrictSize(7.55*cm,5.15*cm)
                    caption=Paragraph(f"{domain.upper()} Figure {index}. {figure.stem.removeprefix(domain+'_').replace('_',' ').title()}.",styles["FigureCaption"])
                    cells.append([image,caption])
                while len(cells)<2: cells.append([Spacer(1,1),Spacer(1,1)])
                panel=Table([[cells[0][0],cells[1][0]],[cells[0][1],cells[1][1]]],colWidths=[8.0*cm,8.0*cm])
                panel.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),2),("RIGHTPADDING",(0,0),(-1,-1),2),("TOPPADDING",(0,0),(-1,-1),2),("BOTTOMPADDING",(0,0),(-1,-1),2)]))
                story.append(KeepTogether(panel))
                if row_start and (row_start+2)%6==0 and row_start+2<len(domain_figures): story.append(PageBreak())
            for figure in connected_figures:
                name=figure.stem.removeprefix(f"{domain}_analysis_")
                record=summary["connected_diagnostics"][name]
                image=Image(str(figure)); image._restrictSize(17*cm,16*cm)
                story.extend([PageBreak(),Paragraph(f"{domain.upper()} | {name.replace('_',' ').title()}",styles["Title"]),image,
                    Paragraph(html.escape(record.get("methods","")),styles["BodyText"]),Spacer(1,.25*cm),
                    Paragraph(html.escape(f"Numerical arrays: {record['data']}. Companion PNG and SVG are saved separately."),styles["FigureCaption"])])
            if tke_figure:
                energy=summary.get("turbulence",{})
                image=Image(str(tke_figure)); image._restrictSize(17.0*cm,16.5*cm)
                story.extend([PageBreak(),Paragraph(f"{domain.upper()} model TKE",styles["Title"]),image,
                    Paragraph(f"Source: {html.escape(str(energy.get('source_variable')))}; {html.escape(str(energy.get('kind')))}. "
                    "Map, site profiles, physical-height evolution and native-level domain maxima. "
                    "Negative samples are retained. High TKE alone does not establish numerical energy injection; "
                    "production, dissipation and transport are not diagnosed from these plots.",styles["FigureCaption"])])
        methods=report.get("scientific_methods",{})
        if methods:
            story.extend([PageBreak(),Paragraph("Scientific methods and references",styles["Title"]),Paragraph(html.escape(methods.get("scope","")),styles["BodyText"]),Spacer(1,.25*cm)])
            for name,definition in methods.get("definitions",{}).items():
                story.extend([Paragraph(name.replace("_"," ").title(),styles["Heading2"]),Paragraph(html.escape(definition),styles["BodyText"])])
            story.append(Paragraph("References",styles["Heading1"]))
            for key,reference in methods.get("references",{}).items():
                story.extend([Paragraph(f'[{html.escape(key)}] {html.escape(reference["title"])}. <link href="{html.escape(reference["url"],quote=True)}" color="#1976A3">{html.escape(reference["url"])}</link>',styles["BodyText"]),Spacer(1,.18*cm)])
        provenance_rows=[]
        for key,value in report.get("provenance",{}).items():
            if key == "configuration" and isinstance(value,dict):
                for component,record in value.items():
                    if isinstance(record,dict):
                        provenance_rows.append((component.replace("_"," ").title(),f"{record.get('path','embedded')} | SHA-256 {record.get('sha256','unavailable')}"))
                    else:
                        provenance_rows.append((component.replace("_"," ").title(),str(record)))
            else:
                provenance_rows.append((key,json.dumps(value,default=str)))
        story.extend([PageBreak(),Paragraph("Reproducibility and provenance",styles["Heading1"]),table_for(provenance_rows)])
    else:
        story=[Paragraph(title,styles["Title"]),Spacer(1,.4*cm)]

    if "ensemble" in report:
        ensemble = report["ensemble"]
        story.extend([table_for([("Ensemble members",ensemble["member_count"]),
                       ("Evaluated domains",", ".join(ensemble["report_domains"])),
                       ("Contour source",ensemble["contour_member"])]),Spacer(1,.4*cm),
            Paragraph("Named members and physics",styles["Heading1"])])
        physics_rows = []
        for name, record in ensemble["members"].items():
            for domain, physics in record.get("physics_by_domain", {}).items():
                labels = {"MP_PHYSICS":"microphysics", "RA_LW_PHYSICS":"longwave", "RA_SW_PHYSICS":"shortwave",
                          "BL_PBL_PHYSICS":"PBL", "SF_SFCLAY_PHYSICS":"surface layer", "CU_PHYSICS":"cumulus"}
                physics_rows.append((f"{name} / {domain}", "; ".join(f"{label}: {physics.get(key)}" for key,label in labels.items())))
        story.append(table_for(physics_rows))
        story.extend([Paragraph("Methods and scope",styles["Heading1"]),table_for(report["methods"].items())])
    if "domains" not in report and "ensemble" not in report:
      for heading,value in report.items():
        if heading == "temporal":
            story.append(PageBreak())
        story.append(Paragraph(str(heading).replace("_"," ").title(),styles["Heading1"]))
        table=Table([[Paragraph("Item",header_style),Paragraph("Result",header_style)]]+simple_rows(value),colWidths=[5*cm,11.5*cm],repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#154360")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),("GRID",(0,0),(-1,-1),.25,colors.grey),("VALIGN",(0,0),(-1,-1),"TOP"),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F4F6F7")]),("FONTSIZE",(0,0),(-1,-1),8),("LEFTPADDING",(0,0),(-1,-1),5),("RIGHTPADDING",(0,0),(-1,-1),5)]))
        story.extend([table,Spacer(1,.35*cm)])
    if figures and "domains" not in report: story.extend([PageBreak(),Paragraph("Diagnostic figures",styles["Heading1"])])
    for figure in (() if "domains" in report else figures):
        image=Image(str(figure)); image._restrictSize(16.5*cm,10.8*cm)
        caption=Path(figure).stem.replace("_"," ").title()
        story.append(KeepTogether([image,Paragraph(caption,styles["FigureCaption"]),Spacer(1,.25*cm)]))
    def footer(canvas,document):
        canvas.saveState(); canvas.setFont("Helvetica",8); canvas.setFillColor(colors.grey)
        canvas.drawString(2*cm,1.1*cm,"Generated by wrf-tools"); canvas.drawRightString(A4[0]-2*cm,1.1*cm,f"Page {document.page}"); canvas.restoreState()
    document=SimpleDocTemplate(str(target),pagesize=A4,rightMargin=1.8*cm,leftMargin=1.8*cm,topMargin=1.7*cm,bottomMargin=1.7*cm,title=title)
    document.build(story,onFirstPage=footer,onLaterPages=footer); return target
