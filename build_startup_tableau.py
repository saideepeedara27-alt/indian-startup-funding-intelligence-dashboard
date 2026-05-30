from __future__ import annotations

import csv
import datetime as dt
import html
import sys
import shutil
import zipfile
from pathlib import Path

import pandas as pd


SOURCE = Path("/Users/d/Downloads/indian_startup_funding_2020_2025_sample.csv")
OUT_DIR = Path("/Users/d/Downloads/startup_tableau_dashboard")
PACKAGE_DIR = OUT_DIR / "package"
DATA_DIR = PACKAGE_DIR / "Data" / "Indian Startup Funding"
WORKBOOK_NAME = "Indian_Startup_Funding_2020_2025_Dashboard"
TWB_PATH = PACKAGE_DIR / f"{WORKBOOK_NAME}.twb"
TWBX_PATH = OUT_DIR / f"{WORKBOOK_NAME}.twbx"
PYDEPS = OUT_DIR / "pydeps"
if PYDEPS.exists():
    sys.path.insert(0, str(PYDEPS))

from tableauhyperapi import Connection, CreateMode, HyperProcess, Inserter, SqlType, TableDefinition, TableName, Telemetry


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def text(value: object) -> str:
    return esc(value).replace("\n", "&#10;")


def fmt_usd(value: float) -> str:
    if abs(value) >= 1_000_000_000:
        return f"${value / 1_000_000_000:.1f}B"
    if abs(value) >= 1_000_000:
        return f"${value / 1_000_000:.1f}M"
    if abs(value) >= 1_000:
        return f"${value / 1_000:.1f}K"
    return f"${value:,.0f}"


def stage_group(round_name: str) -> str:
    mapping = {
        "Pre-Seed": "Early",
        "Seed": "Early",
        "Angel": "Early",
        "Pre-Series A": "Early",
        "Series A": "Growth",
        "Series B": "Growth",
        "Series C": "Late",
        "Series D": "Late",
        "Series E": "Late",
        "Bridge": "Bridge",
        "Growth": "Late",
        "Debt": "Debt",
    }
    return mapping.get(round_name, "Other")


def deal_bucket(amount: float) -> str:
    if amount < 100_000:
        return "< $100K"
    if amount < 1_000_000:
        return "$100K-$1M"
    if amount < 10_000_000:
        return "$1M-$10M"
    if amount < 100_000_000:
        return "$10M-$100M"
    return "$100M+"


def clean_data() -> tuple[pd.DataFrame, dict[str, float]]:
    df = pd.read_csv(SOURCE)
    df["Date"] = pd.to_datetime(df["Date"], dayfirst=True, errors="raise")
    df["Year"] = df["Date"].dt.year
    df["Quarter"] = "Q" + df["Date"].dt.quarter.astype(str)
    df["YearQuarter"] = df["Year"].astype(str) + " " + df["Quarter"]
    df["QuarterStart"] = df["Date"].dt.to_period("Q").dt.start_time
    df["MonthStart"] = df["Date"].dt.to_period("M").dt.start_time
    df["Funding_USD_M"] = df["InvestmentAmount_USD"] / 1_000_000
    df["DealCount"] = 1
    df["StageGroup"] = df["InvestmentType"].map(stage_group)
    df["DealSizeBucket"] = df["InvestmentAmount_USD"].map(deal_bucket)
    df["MegaRoundFlag"] = (df["InvestmentAmount_USD"] >= 100_000_000).astype(int)
    df["PrimaryInvestor"] = df["Investors"].str.split(",").str[0].str.strip()
    df["InvestorCount"] = df["Investors"].str.split(",").map(len)
    df["Date"] = df["Date"].dt.strftime("%Y-%m-%d")
    df["QuarterStart"] = df["QuarterStart"].dt.strftime("%Y-%m-%d")
    df["MonthStart"] = df["MonthStart"].dt.strftime("%Y-%m-%d")

    metrics = {
        "total_funding": float(df["InvestmentAmount_USD"].sum()),
        "deal_count": float(len(df)),
        "avg_deal": float(df["InvestmentAmount_USD"].mean()),
        "median_deal": float(df["InvestmentAmount_USD"].median()),
        "mega_rounds": float(df["MegaRoundFlag"].sum()),
        "mega_funding": float(df.loc[df["MegaRoundFlag"].eq(1), "InvestmentAmount_USD"].sum()),
        "startup_count": float(df["Startup"].nunique()),
        "investor_count": float(df["Investors"].str.split(",").explode().str.strip().nunique()),
    }
    return df, metrics


def save_csvs(df: pd.DataFrame, metrics: dict[str, float]) -> dict[str, pd.DataFrame]:
    shutil.rmtree(PACKAGE_DIR, ignore_errors=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    cleaned = df.copy()
    cleaned.to_csv(DATA_DIR / "startup_funding_cleaned.csv", index=False)

    trend = (
        df.groupby(["QuarterStart", "YearQuarter"], as_index=False)
        .agg(Funding_USD=("InvestmentAmount_USD", "sum"), DealCount=("DealCount", "sum"), AvgDeal_USD=("InvestmentAmount_USD", "mean"))
        .sort_values("QuarterStart")
    )
    industry = (
        df.groupby("Industry", as_index=False)
        .agg(Funding_USD=("InvestmentAmount_USD", "sum"), DealCount=("DealCount", "sum"), AvgDeal_USD=("InvestmentAmount_USD", "mean"))
        .sort_values("Funding_USD", ascending=False)
    )
    city = (
        df.groupby("City", as_index=False)
        .agg(Funding_USD=("InvestmentAmount_USD", "sum"), DealCount=("DealCount", "sum"), AvgDeal_USD=("InvestmentAmount_USD", "mean"))
        .sort_values("Funding_USD", ascending=False)
    )
    rounds = (
        df.groupby(["InvestmentType", "StageGroup"], as_index=False)
        .agg(Funding_USD=("InvestmentAmount_USD", "sum"), DealCount=("DealCount", "sum"), AvgDeal_USD=("InvestmentAmount_USD", "mean"))
        .sort_values("Funding_USD", ascending=False)
    )
    startups = (
        df.groupby("Startup", as_index=False)
        .agg(
            Funding_USD=("InvestmentAmount_USD", "sum"),
            DealCount=("DealCount", "sum"),
            AvgDeal_USD=("InvestmentAmount_USD", "mean"),
            PrimaryIndustry=("Industry", lambda s: s.mode().iat[0]),
            PrimaryCity=("City", lambda s: s.mode().iat[0]),
        )
        .sort_values("Funding_USD", ascending=False)
        .head(12)
    )

    investor_rows = []
    for _, row in df.iterrows():
        investors = [part.strip() for part in str(row["Investors"]).split(",") if part.strip()]
        if not investors:
            continue
        attributed = row["InvestmentAmount_USD"] / len(investors)
        for investor in investors:
            investor_rows.append(
                {
                    "Investor": investor,
                    "AttributedFunding_USD": attributed,
                    "Participations": 1,
                    "AvgAttributedCheck_USD": attributed,
                }
            )
    investors = pd.DataFrame(investor_rows)
    investors = (
        investors.groupby("Investor", as_index=False)
        .agg(
            AttributedFunding_USD=("AttributedFunding_USD", "sum"),
            Participations=("Participations", "sum"),
            AvgAttributedCheck_USD=("AvgAttributedCheck_USD", "mean"),
        )
        .sort_values("AttributedFunding_USD", ascending=False)
        .head(12)
    )

    for table in [trend, industry, city, rounds, startups]:
        table["Funding_USD_M"] = (table["Funding_USD"] / 1_000_000).round(1)
        table["AvgDeal_USD_M"] = (table["AvgDeal_USD"] / 1_000_000).round(1)
    investors["AttributedFunding_USD_M"] = (investors["AttributedFunding_USD"] / 1_000_000).round(1)
    investors["AvgAttributedCheck_USD_M"] = (investors["AvgAttributedCheck_USD"] / 1_000_000).round(1)

    outputs = {
        "trend_by_quarter.csv": trend,
        "industry_summary.csv": industry,
        "city_summary.csv": city,
        "round_summary.csv": rounds,
        "top_startups.csv": startups,
        "top_investors.csv": investors,
    }
    for filename, table in outputs.items():
        table.to_csv(DATA_DIR / filename, index=False, quoting=csv.QUOTE_MINIMAL)
        write_hyper(filename.replace(".csv", ".hyper"), table, dataset_columns()[filename])
    return outputs


Column = tuple[str, str, str, str]


def dataset_columns() -> dict[str, list[Column]]:
    return {
        "trend_by_quarter.csv": [
            ("QuarterStart", "date", "dimension", "ordinal"),
            ("YearQuarter", "string", "dimension", "nominal"),
            ("Funding_USD", "real", "measure", "quantitative"),
            ("Funding_USD_M", "real", "measure", "quantitative"),
            ("DealCount", "integer", "measure", "quantitative"),
            ("AvgDeal_USD", "real", "measure", "quantitative"),
            ("AvgDeal_USD_M", "real", "measure", "quantitative"),
        ],
        "industry_summary.csv": [
            ("Industry", "string", "dimension", "nominal"),
            ("Funding_USD", "real", "measure", "quantitative"),
            ("Funding_USD_M", "real", "measure", "quantitative"),
            ("DealCount", "integer", "measure", "quantitative"),
            ("AvgDeal_USD", "real", "measure", "quantitative"),
            ("AvgDeal_USD_M", "real", "measure", "quantitative"),
        ],
        "city_summary.csv": [
            ("City", "string", "dimension", "nominal"),
            ("Funding_USD", "real", "measure", "quantitative"),
            ("Funding_USD_M", "real", "measure", "quantitative"),
            ("DealCount", "integer", "measure", "quantitative"),
            ("AvgDeal_USD", "real", "measure", "quantitative"),
            ("AvgDeal_USD_M", "real", "measure", "quantitative"),
        ],
        "round_summary.csv": [
            ("InvestmentType", "string", "dimension", "nominal"),
            ("StageGroup", "string", "dimension", "nominal"),
            ("Funding_USD", "real", "measure", "quantitative"),
            ("Funding_USD_M", "real", "measure", "quantitative"),
            ("DealCount", "integer", "measure", "quantitative"),
            ("AvgDeal_USD", "real", "measure", "quantitative"),
            ("AvgDeal_USD_M", "real", "measure", "quantitative"),
        ],
        "top_investors.csv": [
            ("Investor", "string", "dimension", "nominal"),
            ("AttributedFunding_USD", "real", "measure", "quantitative"),
            ("AttributedFunding_USD_M", "real", "measure", "quantitative"),
            ("Participations", "integer", "measure", "quantitative"),
            ("AvgAttributedCheck_USD", "real", "measure", "quantitative"),
            ("AvgAttributedCheck_USD_M", "real", "measure", "quantitative"),
        ],
        "top_startups.csv": [
            ("Startup", "string", "dimension", "nominal"),
            ("Funding_USD", "real", "measure", "quantitative"),
            ("Funding_USD_M", "real", "measure", "quantitative"),
            ("DealCount", "integer", "measure", "quantitative"),
            ("AvgDeal_USD", "real", "measure", "quantitative"),
            ("AvgDeal_USD_M", "real", "measure", "quantitative"),
            ("PrimaryIndustry", "string", "dimension", "nominal"),
            ("PrimaryCity", "string", "dimension", "nominal"),
        ],
    }


def metadata_type(datatype: str) -> str:
    return {"string": "129", "integer": "20", "real": "5", "date": "135"}.get(datatype, "129")


def hyper_type(datatype: str):
    if datatype == "integer":
        return SqlType.big_int()
    if datatype == "real":
        return SqlType.double()
    if datatype == "date":
        return SqlType.date()
    return SqlType.text()


def hyper_value(value: object, datatype: str):
    if pd.isna(value):
        return None
    if datatype == "date":
        if isinstance(value, dt.date):
            return value
        return dt.date.fromisoformat(str(value)[:10])
    if datatype == "integer":
        return int(value)
    if datatype == "real":
        return float(value)
    return str(value)


def write_hyper(filename: str, table: pd.DataFrame, columns: list[Column]) -> None:
    path = DATA_DIR / filename
    if path.exists():
        path.unlink()
    table_name = TableName("Extract", "Extract")
    table_definition = TableDefinition(
        table_name=table_name,
        columns=[TableDefinition.Column(col, hyper_type(datatype)) for col, datatype, _role, _typ in columns],
    )
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, "startup_funding_dashboard") as hyper:
        with Connection(hyper.endpoint, path, CreateMode.CREATE_AND_REPLACE) as connection:
            connection.catalog.create_schema("Extract")
            connection.catalog.create_table(table_definition)
            rows = [
                [hyper_value(row[col], datatype) for col, datatype, _role, _typ in columns]
                for _, row in table.iterrows()
            ]
            with Inserter(connection, table_definition) as inserter:
                inserter.add_rows(rows)
                inserter.execute()


def datasource_xml(name: str, caption: str, filename: str, columns: list[Column]) -> str:
    metadata = [
        "          <metadata-record class='capability'>",
        "            <remote-name />",
        "            <remote-type>0</remote-type>",
        "            <parent-name>[Extract]</parent-name>",
        "            <remote-alias />",
        "            <aggregation>Count</aggregation>",
        "            <contains-null>true</contains-null>",
        "          </metadata-record>",
    ]
    for idx, (col, datatype, _role, _type) in enumerate(columns):
        aggregation = "Sum" if datatype in {"integer", "real"} else "Count"
        metadata.append(
            f"""          <metadata-record class='column'>
            <remote-name>{esc(col)}</remote-name>
            <remote-type>{metadata_type(datatype)}</remote-type>
            <local-name>[{esc(col)}]</local-name>
            <parent-name>[Extract]</parent-name>
            <remote-alias>{esc(col)}</remote-alias>
            <ordinal>{idx}</ordinal>
            <local-type>{datatype}</local-type>
            <aggregation>{aggregation}</aggregation>
            <contains-null>true</contains-null>
          </metadata-record>"""
        )
    metadata_xml = "\n".join(metadata)
    root_columns = "\n".join(
        f"      <column aggregation='Sum' datatype='{datatype}' name='[{esc(col)}]' role='{role}' type='{typ}' />"
        if datatype in {"integer", "real"}
        else f"      <column datatype='{datatype}' name='[{esc(col)}]' role='{role}' type='{typ}' />"
        for col, datatype, role, typ in columns
    )
    return f"""    <datasource caption='{esc(caption)}' inline='true' name='{esc(name)}' version='18.1'>
      <connection class='federated'>
        <named-connections>
          <named-connection caption='{esc(caption)}' name='hyper.{esc(name)}'>
            <connection authentication='auth-none' author-locale='en_US' class='hyper' dbname='Data/Indian Startup Funding/{esc(filename)}' default-settings='yes' sslmode='' username='tableau_internal_user' />
          </named-connection>
        </named-connections>
        <relation connection='hyper.{esc(name)}' name='Extract' table='[Extract].[Extract]' type='table' />
        <metadata-records>
{metadata_xml}
        </metadata-records>
      </connection>
      <aliases enabled='yes' />
{root_columns}
      <layout dim-percentage='0.5' measure-percentage='0.4' dim-ordering='alphabetic' measure-ordering='alphabetic' show-structure='true' />
    </datasource>"""


def column_ref(ds: str, instance: str) -> str:
    return f"[{ds}].[{instance}]"


def dep_column(col: str, datatype: str, role: str, typ: str, aggregation: str | None = None) -> str:
    agg = f" aggregation='{aggregation}'" if aggregation else ""
    return f"            <column{agg} datatype='{datatype}' name='[{esc(col)}]' role='{role}' type='{typ}' />"


def instance(col: str, derivation: str, name: str, typ: str) -> str:
    return f"            <column-instance column='[{esc(col)}]' derivation='{derivation}' name='[{esc(name)}]' pivot='key' type='{typ}' />"


def worksheet_bar(
    name: str,
    title: str,
    ds: str,
    caption: str,
    dim_col: str,
    measure_col: str,
    measure_label: str,
    color: str = "#4e79a7",
    dim_extra_cols: list[tuple[str, str]] | None = None,
) -> str:
    dim_inst = f"none:{dim_col}:nk"
    sum_inst = f"sum:{measure_col}:qk"
    deps = [
        dep_column(dim_col, "string", "dimension", "nominal"),
        dep_column(measure_col, "real", "measure", "quantitative", "Sum"),
        instance(dim_col, "None", dim_inst, "nominal"),
        instance(measure_col, "Sum", sum_inst, "quantitative"),
    ]
    for col, datatype in dim_extra_cols or []:
        deps.append(dep_column(col, datatype, "dimension" if datatype == "string" else "measure", "nominal" if datatype == "string" else "quantitative", "Sum" if datatype != "string" else None))
    deps_xml = "\n".join(deps)
    return f"""    <worksheet name='{esc(name)}'>
      <layout-options><title><formatted-text><run fontsize='14' fontcolor='#303030'>{esc(title)}</run></formatted-text></title></layout-options>
      <table>
        <view>
          <datasources><datasource caption='{esc(caption)}' name='{esc(ds)}' /></datasources>
          <datasource-dependencies datasource='{esc(ds)}'>
{deps_xml}
          </datasource-dependencies>
          <sort class='computed' column='{esc(column_ref(ds, dim_inst))}' direction='DESC' using='{esc(column_ref(ds, sum_inst))}' />
          <aggregation value='true' />
        </view>
        <style>
          <style-rule element='axis'><format attr='title' scope='cols' value='{esc(measure_label)}' /><format attr='tick-color' scope='cols' value='#d8dee9' /></style-rule>
          <style-rule element='mark'><format attr='color' value='{color}' /></style-rule>
          <style-rule element='worksheet'><format attr='display-field-labels' scope='rows' value='false' /><format attr='font-family' value='Tableau Book' /></style-rule>
          <style-rule element='title'><format attr='font-size' value='13' /><format attr='font-weight' value='bold' /><format attr='color' value='#111827' /></style-rule>
          <style-rule element='gridline'><format attr='line-visibility' scope='cols' value='off' /></style-rule>
          <style-rule element='pane'><format attr='background-color' value='#ffffff' /></style-rule>
        </style>
        <panes>
          <pane id='2'><view><breakdown value='auto' /></view><mark class='Bar' />
            <encodings>
              <color column='{esc(column_ref(ds, dim_inst))}' />
              <text column='{esc(column_ref(ds, sum_inst))}' />
            </encodings>
            <customized-tooltip>
              <formatted-text>
                <run fontcolor='#6b7280'>{esc(dim_col)}: </run><run bold='true'>&lt;{esc(column_ref(ds, dim_inst))}&gt;&#10;</run>
                <run fontcolor='#6b7280'>{esc(measure_label)}: </run><run bold='true'>&lt;{esc(column_ref(ds, sum_inst))}&gt;</run>
              </formatted-text>
            </customized-tooltip>
            <style><style-rule element='mark'><format attr='mark-labels-show' value='true' /><format attr='mark-labels-cull' value='true' /></style-rule></style>
          </pane>
        </panes>
        <rows>{esc(column_ref(ds, dim_inst))}</rows>
        <cols>{esc(column_ref(ds, sum_inst))}</cols>
      </table>
    </worksheet>"""


def worksheet_line(name: str, title: str, ds: str, caption: str, dim_col: str, measure_col: str) -> str:
    dim_inst = f"none:{dim_col}:nk"
    sum_inst = f"sum:{measure_col}:qk"
    return f"""    <worksheet name='{esc(name)}'>
      <layout-options><title><formatted-text><run fontsize='14' fontcolor='#303030'>{esc(title)}</run></formatted-text></title></layout-options>
      <table>
        <view>
          <datasources><datasource caption='{esc(caption)}' name='{esc(ds)}' /></datasources>
          <datasource-dependencies datasource='{esc(ds)}'>
{dep_column(dim_col, 'string', 'dimension', 'nominal')}
{dep_column(measure_col, 'real', 'measure', 'quantitative', 'Sum')}
{instance(dim_col, 'None', dim_inst, 'nominal')}
{instance(measure_col, 'Sum', sum_inst, 'quantitative')}
          </datasource-dependencies>
          <aggregation value='true' />
        </view>
        <style>
          <style-rule element='axis'><format attr='title' scope='rows' value='Funding, $M' /><format attr='tick-color' scope='rows' value='#d8dee9' /></style-rule>
          <style-rule element='mark'><format attr='color' value='#0f766e' /></style-rule>
          <style-rule element='worksheet'><format attr='display-field-labels' scope='cols' value='false' /><format attr='font-family' value='Tableau Book' /></style-rule>
          <style-rule element='title'><format attr='font-size' value='13' /><format attr='font-weight' value='bold' /><format attr='color' value='#111827' /></style-rule>
          <style-rule element='pane'><format attr='background-color' value='#ffffff' /></style-rule>
        </style>
        <panes>
          <pane id='2'><view><breakdown value='auto' /></view><mark class='Line' />
            <encodings><text column='{esc(column_ref(ds, sum_inst))}' /></encodings>
          </pane>
        </panes>
        <rows>{esc(column_ref(ds, sum_inst))}</rows>
        <cols>{esc(column_ref(ds, dim_inst))}</cols>
      </table>
    </worksheet>"""


def worksheet_table(name: str, title: str, ds: str, caption: str, columns: list[tuple[str, str]], text_col: str) -> str:
    deps = []
    row_refs = []
    for col, datatype in columns:
        role = "dimension" if datatype == "string" else "measure"
        typ = "nominal" if datatype == "string" else "quantitative"
        deps.append(dep_column(col, datatype, role, typ, "Sum" if datatype in {"integer", "real"} else None))
        deriv = "None" if datatype == "string" else "Sum"
        suffix = "nk" if datatype == "string" else "qk"
        inst = f"{'none' if datatype == 'string' else 'sum'}:{col}:{suffix}"
        deps.append(instance(col, deriv, inst, typ))
        if col != text_col:
            row_refs.append(column_ref(ds, inst))
    text_inst = f"none:{text_col}:nk"
    return f"""    <worksheet name='{esc(name)}'>
      <layout-options><title><formatted-text><run fontsize='14' fontcolor='#303030'>{esc(title)}</run></formatted-text></title></layout-options>
      <table>
        <view>
          <datasources><datasource caption='{esc(caption)}' name='{esc(ds)}' /></datasources>
          <datasource-dependencies datasource='{esc(ds)}'>
{chr(10).join(deps)}
          </datasource-dependencies>
          <aggregation value='true' />
        </view>
        <style><style-rule element='worksheet'><format attr='display-field-labels' scope='rows' value='false' /></style-rule></style>
        <panes>
          <pane id='2'><view><breakdown value='auto' /></view><mark class='Automatic' />
            <encodings><text column='{esc(column_ref(ds, text_inst))}' /></encodings>
            <style><style-rule element='mark'><format attr='mark-labels-show' value='true' /></style-rule></style>
          </pane>
        </panes>
        <rows>{esc(' / '.join(row_refs))}</rows>
        <cols />
      </table>
    </worksheet>"""


def zone_style(background: str = "#ffffff", border: str = "#e5e7eb", margin: int = 8, padding: int = 6) -> str:
    return f"""<zone-style>
              <format attr='background-color' value='{background}' />
              <format attr='border-color' value='{border}' />
              <format attr='border-style' value='solid' />
              <format attr='border-width' value='1' />
              <format attr='margin' value='{margin}' />
              <format attr='padding' value='{padding}' />
            </zone-style>"""


def static_text_zone(
    zone_id: int,
    x: int,
    y: int,
    w: int,
    h: int,
    runs: list[dict[str, str]],
    background: str = "#ffffff",
    border: str = "#e5e7eb",
    margin: int = 8,
    padding: int = 6,
) -> str:
    run_xml = ""
    for run in runs:
        attrs = " ".join(f"{k}='{esc(v)}'" for k, v in run.items() if k != "text")
        run_xml += f"<run {attrs}>{text(run['text'])}</run>"
    return f"""          <zone h='{h}' id='{zone_id}' type='text' w='{w}' x='{x}' y='{y}'>
            <formatted-text>{run_xml}</formatted-text>
            {zone_style(background, border, margin, padding)}
          </zone>"""


def sheet_zone(zone_id: int, name: str, x: int, y: int, w: int, h: int, title: bool = True) -> str:
    show_title = "true" if title else "false"
    return f"""          <zone h='{h}' id='{zone_id}' name='{esc(name)}' show-title='{show_title}' w='{w}' x='{x}' y='{y}'>
            {zone_style('#ffffff', '#d6dde8', 5, 4)}
          </zone>"""


def dashboard_xml(metrics: dict[str, float], top_industry: str, top_city: str) -> str:
    total = fmt_usd(metrics["total_funding"])
    deals = f"{metrics['deal_count']:,.0f}"
    avg_deal = fmt_usd(metrics["avg_deal"])
    median_deal = fmt_usd(metrics["median_deal"])
    mega_share = metrics["mega_funding"] / metrics["total_funding"] if metrics["total_funding"] else 0
    mega_funding = fmt_usd(metrics["mega_funding"])
    insight = f"{top_industry} leads by funded capital, {top_city} is the strongest city cluster, and mega-rounds contribute {mega_share:.0%} of all dollars."
    executive_zones = [
        static_text_zone(
            100,
            0,
            0,
            100000,
            10500,
            [
                {"text": "INDIAN STARTUP FUNDING INTELLIGENCE\n", "fontsize": "9", "fontcolor": "#a7f3d0", "bold": "true"},
                {"text": "Capital flows, sector leaders, and investor concentration | 2020-2025", "fontsize": "20", "fontcolor": "#f8fafc", "bold": "true"},
            ],
            "#0f172a",
            "#0f172a",
            0,
            10,
        ),
        static_text_zone(101, 0, 10800, 100000, 5500, [{"text": insight, "fontsize": "11", "fontcolor": "#334155"}], "#eaf8f3", "#b7e4d2", 4, 8),
        static_text_zone(102, 0, 17000, 19000, 10500, [{"text": "TOTAL FUNDING\n", "fontsize": "8", "fontcolor": "#64748b", "bold": "true"}, {"text": total, "fontsize": "22", "bold": "true", "fontcolor": "#0f766e"}], "#ffffff", "#b7e4d2"),
        static_text_zone(103, 20200, 17000, 18000, 10500, [{"text": "DEALS\n", "fontsize": "8", "fontcolor": "#64748b", "bold": "true"}, {"text": deals, "fontsize": "22", "bold": "true", "fontcolor": "#b45309"}], "#ffffff", "#fed7aa"),
        static_text_zone(104, 39400, 17000, 19000, 10500, [{"text": "AVG CHECK\n", "fontsize": "8", "fontcolor": "#64748b", "bold": "true"}, {"text": avg_deal, "fontsize": "22", "bold": "true", "fontcolor": "#4338ca"}], "#ffffff", "#c7d2fe"),
        static_text_zone(105, 59600, 17000, 19000, 10500, [{"text": "MEDIAN CHECK\n", "fontsize": "8", "fontcolor": "#64748b", "bold": "true"}, {"text": median_deal, "fontsize": "22", "bold": "true", "fontcolor": "#7c3aed"}], "#ffffff", "#ddd6fe"),
        static_text_zone(106, 79800, 17000, 20200, 10500, [{"text": "MEGA ROUND CAPITAL\n", "fontsize": "8", "fontcolor": "#64748b", "bold": "true"}, {"text": mega_funding, "fontsize": "22", "bold": "true", "fontcolor": "#be123c"}], "#ffffff", "#fecdd3"),
        sheet_zone(1, "Quarterly Funding Trend", 0, 29500, 61000, 30500),
        sheet_zone(2, "Round Mix", 62500, 29500, 37500, 30500),
        sheet_zone(3, "Industry Funding", 0, 62000, 49000, 38000),
        sheet_zone(4, "City Funding", 51000, 62000, 49000, 38000),
    ]
    deep_dive_zones = [
        static_text_zone(200, 0, 0, 100000, 8000, [{"text": "Market Deep Dive\n", "fontsize": "20", "fontcolor": "#f8fafc", "bold": "true"}, {"text": "Who funded the market and which companies absorbed the most capital", "fontsize": "10", "fontcolor": "#cbd5e1"}], "#111827", "#111827", 0, 10),
        sheet_zone(5, "Top Investors", 0, 9500, 49000, 42000),
        sheet_zone(6, "Top Startups", 51000, 9500, 49000, 42000),
        sheet_zone(7, "Industry Funding", 0, 53500, 49000, 46500),
        sheet_zone(8, "City Funding", 51000, 53500, 49000, 46500),
    ]
    return f"""    <dashboard name='Executive Funding Board'>
      <layout-options><title><formatted-text><run fontsize='16'>Indian Startup Funding Intelligence</run></formatted-text></title></layout-options>
      <style><style-rule element='dash-container'><format attr='background-color' value='#f6f8fb' /></style-rule></style>
      <size maxheight='1000' maxwidth='1600' minheight='1000' minwidth='1600' />
      <zones>
        <zone h='100000' id='99' type='layout-basic' w='100000' x='0' y='0'>
{chr(10).join(executive_zones)}
        </zone>
      </zones>
    </dashboard>
    <dashboard name='Market Deep Dive'>
      <layout-options><title><formatted-text><run fontsize='16'>Startup Funding Market Deep Dive</run></formatted-text></title></layout-options>
      <style><style-rule element='dash-container'><format attr='background-color' value='#f6f8fb' /></style-rule></style>
      <size maxheight='1000' maxwidth='1600' minheight='1000' minwidth='1600' />
      <zones>
        <zone h='100000' id='199' type='layout-basic' w='100000' x='0' y='0'>
{chr(10).join(deep_dive_zones)}
        </zone>
      </zones>
    </dashboard>"""


def build_workbook(df: pd.DataFrame, metrics: dict[str, float]) -> str:
    columns = dataset_columns()
    datasources = [
        datasource_xml(
            "trend",
            "Quarterly Funding Trend",
            "trend_by_quarter.hyper",
            columns["trend_by_quarter.csv"],
        ),
        datasource_xml(
            "industry",
            "Industry Summary",
            "industry_summary.hyper",
            columns["industry_summary.csv"],
        ),
        datasource_xml(
            "city",
            "City Summary",
            "city_summary.hyper",
            columns["city_summary.csv"],
        ),
        datasource_xml(
            "rounds",
            "Round Summary",
            "round_summary.hyper",
            columns["round_summary.csv"],
        ),
        datasource_xml(
            "investors",
            "Top Investors",
            "top_investors.hyper",
            columns["top_investors.csv"],
        ),
        datasource_xml(
            "startups",
            "Top Startups",
            "top_startups.hyper",
            columns["top_startups.csv"],
        ),
    ]

    top_industry = df.groupby("Industry")["InvestmentAmount_USD"].sum().idxmax()
    top_city = df.groupby("City")["InvestmentAmount_USD"].sum().idxmax()
    worksheets = [
        worksheet_line("Quarterly Funding Trend", "Funding Trend by Quarter", "trend", "Quarterly Funding Trend", "YearQuarter", "Funding_USD_M"),
        worksheet_bar("Industry Funding", "Top Industries by Funding", "industry", "Industry Summary", "Industry", "Funding_USD_M", "Funding, $M", "#2563eb"),
        worksheet_bar("City Funding", "City Funding Leaderboard", "city", "City Summary", "City", "Funding_USD_M", "Funding, $M", "#059669"),
        worksheet_bar("Round Mix", "Funding by Round Type", "rounds", "Round Summary", "InvestmentType", "Funding_USD_M", "Funding, $M", "#d97706"),
        worksheet_bar("Top Investors", "Top Investors by Attributed Capital", "investors", "Top Investors", "Investor", "AttributedFunding_USD_M", "Attributed funding, $M", "#7c3aed"),
        worksheet_bar("Top Startups", "Top Startups by Total Funding", "startups", "Top Startups", "Startup", "Funding_USD_M", "Funding, $M", "#dc2626"),
    ]

    windows = [
        "    <window class='dashboard' maximized='true' name='Executive Funding Board'><viewpoints>"
        + "".join(f"<viewpoint name='{esc(name)}' />" for name in ["Quarterly Funding Trend", "Industry Funding", "City Funding", "Round Mix", "Top Investors", "Top Startups"])
        + "</viewpoints><active id='-1' /></window>",
        "    <window class='dashboard' maximized='true' name='Market Deep Dive'><viewpoints>"
        + "".join(f"<viewpoint name='{esc(name)}' />" for name in ["Industry Funding", "City Funding", "Top Investors", "Top Startups"])
        + "</viewpoints><active id='-1' /></window>",
    ]
    for name in ["Quarterly Funding Trend", "Industry Funding", "City Funding", "Round Mix", "Top Investors", "Top Startups"]:
        windows.append(f"    <window class='worksheet' name='{esc(name)}'><cards><edge name='left'><strip size='160'><card type='pages' /><card type='filters' /><card type='marks' /></strip></edge><edge name='top'><strip size='31'><card type='columns' /></strip><strip size='31'><card type='rows' /></strip><strip size='31'><card type='title' /></strip></edge></cards></window>")

    return f"""<?xml version='1.0' encoding='utf-8' ?>
<workbook locale='en_US' source-build='2026.1.0 (0000.0.0.0)' source-platform='mac' version='18.1' xmlns:user='http://www.tableausoftware.com/xml/user'>
  <preferences>
    <preference name='ui.encoding.shelf.height' value='24' />
    <preference name='ui.shelf.height' value='26' />
  </preferences>
  <style-theme name='smooth' />
  <datasources>
{chr(10).join(datasources)}
  </datasources>
  <worksheets>
{chr(10).join(worksheets)}
  </worksheets>
  <dashboards>
{dashboard_xml(metrics, top_industry, top_city)}
  </dashboards>
  <windows source-height='32'>
{chr(10).join(windows)}
  </windows>
</workbook>
"""


def package_workbook() -> None:
    if TWBX_PATH.exists():
        TWBX_PATH.unlink()
    with zipfile.ZipFile(TWBX_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in PACKAGE_DIR.rglob("*"):
            if path.is_file():
                zf.write(path, path.relative_to(PACKAGE_DIR))


def main() -> None:
    df, metrics = clean_data()
    save_csvs(df, metrics)
    workbook_xml = build_workbook(df, metrics)
    TWB_PATH.write_text(workbook_xml, encoding="utf-8")
    package_workbook()

    print(f"Rows: {len(df):,}")
    print(f"Total funding: {fmt_usd(metrics['total_funding'])}")
    print(f"Deals: {metrics['deal_count']:,.0f}")
    print(f"Avg deal: {fmt_usd(metrics['avg_deal'])}")
    print(f"Mega rounds: {metrics['mega_rounds']:,.0f}")
    print(f"Workbook: {TWBX_PATH}")


if __name__ == "__main__":
    main()
