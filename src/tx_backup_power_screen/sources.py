"""Download and cache the public inputs. Downloads go to data/raw/external/
(gitignored) and are never modified. Only the configured fields are read:
contact names, phone numbers and e-mail addresses are never requested."""
from __future__ import annotations

import io
import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "raw" / "external"
UA: dict = {}   # requests sends its own default agent


def _download(url: str, dest: Path) -> Path:
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=600, headers=UA) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    tmp.replace(dest)
    return dest


def arcgis_query(url: str, where: str, fields: list[str], page: int = 1000) -> pd.DataFrame:
    """All rows of an ArcGIS layer matching `where`, configured fields only,
    with point coordinates (WGS84) as lon/lat."""
    rows, offset = [], 0
    while True:
        r = requests.get(url + "/query", params={
            "where": where, "outFields": ",".join(fields), "returnGeometry": "true", "outSR": 4326,
            "f": "json", "resultOffset": offset, "resultRecordCount": page}, timeout=180, headers=UA)
        r.raise_for_status()
        js = r.json()
        if "error" in js:
            raise RuntimeError(f"{url}: {js['error']}")
        feats = js.get("features", [])
        for f in feats:
            a = dict(f["attributes"])
            g = f.get("geometry") or {}
            a["lon"], a["lat"] = g.get("x"), g.get("y")
            rows.append(a)
        if len(feats) < page and not js.get("exceededTransferLimit"):
            break
        offset += len(feats)
    return pd.DataFrame(rows)


def layer(name: str, spec: dict) -> pd.DataFrame:
    out = CACHE / "facilities" / f"{name}.parquet"
    if out.exists():
        return pd.read_parquet(out)
    if "cms_id" in spec:
        d = cms_dataset(spec["cms_id"], spec["fields"])
    else:
        d = arcgis_query(spec["url"], spec["where"], spec["fields"])
    out.parent.mkdir(parents=True, exist_ok=True)
    d.to_parquet(out, index=False)
    return d


def cms_dataset(dataset_id: str, fields: list[str], state: str = "TX", page: int = 1000) -> pd.DataFrame:
    """CMS Provider Data Catalog rows for one state, configured fields only."""
    url = f"https://data.cms.gov/provider-data/api/1/datastore/query/{dataset_id}/0"
    rows, offset = [], 0
    params = {"conditions[0][property]": "state", "conditions[0][value]": state, "limit": page}
    for i, f in enumerate(fields):
        params[f"properties[{i}]"] = f
    while True:
        r = requests.get(url, params={**params, "offset": offset}, timeout=180, headers=UA)
        r.raise_for_status()
        res = r.json()["results"]
        rows += res
        if len(res) < page:
            break
        offset += page
    return pd.DataFrame(rows)[fields]


def census_geocode(d: pd.DataFrame, id_col: str, street: str, city: str, state: str, zip_col: str) -> pd.DataFrame:
    """Census Geocoder batch (public, no key): adds lon/lat and match type."""
    buf = io.StringIO()
    d[[id_col, street, city, state, zip_col]].to_csv(buf, header=False, index=False)
    r = requests.post("https://geocoding.geo.census.gov/geocoder/locations/addressbatch",
                      data={"benchmark": "Public_AR_Current"},
                      files={"addressFile": ("a.csv", buf.getvalue(), "text/csv")}, timeout=600, headers=UA)
    r.raise_for_status()
    g = pd.read_csv(io.StringIO(r.text), header=None, dtype=str,
                    names=["id", "input", "match", "match_type", "matched", "lonlat", "tiger", "side"])
    ll = g.lonlat.str.split(",", expand=True)
    g["lon"], g["lat"] = pd.to_numeric(ll[0]), pd.to_numeric(ll[1])
    g = g[["id", "match", "match_type", "lon", "lat"]].rename(columns={"id": id_col})
    return d.merge(g, on=id_col, how="left")


def eaglei_year(spec: dict, year: int, state_fips: str = "48") -> pd.DataFrame:
    """EAGLE-I 15-minute county outages for one year, the state's counties only."""
    out = CACHE / "eaglei" / f"eaglei_{state_fips}_{year}.parquet"
    if out.exists():
        return pd.read_parquet(out)
    files = {f["name"]: f["download_url"] for f in requests.get(spec["article"], timeout=60, headers=UA).json()["files"]}
    url = next(u for n, u in files.items() if str(year) in n and n.endswith(".csv"))
    parts = []
    with requests.get(url, stream=True, timeout=600, headers=UA) as r:
        r.raise_for_status()
        r.raw.decode_content = True
        # the 2023 file names the count column "sum"
        for ch in pd.read_csv(r.raw, dtype={"fips_code": str}, chunksize=2_000_000,
                              usecols=lambda c: c in ("fips_code", "customers_out", "sum", "run_start_time")):
            ch = ch.rename(columns={"sum": "customers_out"})
            ch = ch[ch.fips_code.str.zfill(5).str[:2] == state_fips]
            if len(ch):
                parts.append(ch)
    d = pd.concat(parts, ignore_index=True)
    d["fips_code"] = d.fips_code.str.zfill(5)
    d["run_start_time"] = pd.to_datetime(d.run_start_time)
    out.parent.mkdir(parents=True, exist_ok=True)
    d.to_parquet(out, index=False)
    return d


def eaglei_customers(spec: dict) -> pd.DataFrame:
    """EAGLE-I modelled customers per county (MCC.csv, 2022)."""
    files = {f["name"]: f["download_url"] for f in requests.get(spec["article"], timeout=60, headers=UA).json()["files"]}
    path = _download(files["MCC.csv"], CACHE / "eaglei" / "MCC.csv")
    m = pd.read_csv(path, dtype={"County_FIPS": str})
    m["fips_code"] = m.County_FIPS.str.zfill(5)
    return m[["fips_code", "Customers"]].rename(columns={"Customers": "customers"})


def nri_tracts(spec: dict, state_fips: str = "48") -> pd.DataFrame:
    out = CACHE / f"nri_tracts_{state_fips}.parquet"
    if out.exists():
        return pd.read_parquet(out)
    d = arcgis_query(spec["url"], f"STATEFIPS='{state_fips}'", spec["fields"]).drop(columns=["lon", "lat"])
    d.to_parquet(out, index=False)
    return d


def svi_tracts(spec: dict) -> pd.DataFrame:
    path = _download(spec["url"], CACHE / Path(spec["url"]).name)
    return pd.read_csv(path, usecols=spec["fields"], dtype={"FIPS": str})


def tract_shapes(spec: dict) -> gpd.GeoDataFrame:
    path = _download(spec["url"], CACHE / Path(spec["url"]).name)
    g = gpd.read_file(f"zip://{path}")
    g["county"] = g.NAMELSADCO.str.replace(" County", "", regex=False)
    return g[["GEOID", "COUNTYFP", "county", "geometry"]]


def comstock_buildings(spec: dict, county_fips: str) -> pd.DataFrame:
    """ComStock baseline buildings of one county (5-digit FIPS)."""
    url = spec["url"].format(g=f"G{county_fips[:2]}0{county_fips[2:]}0")
    path = _download(url, CACHE / "comstock" / Path(url).name)
    return pd.read_parquet(path, columns=["weight", "in.sqft..ft2", "in.comstock_building_type",
                                          "out.electricity.total.peak_demand..kw",
                                          "out.electricity.total.energy_consumption..kwh"])


def _quadkey(lon: float, lat: float, z: int) -> str:
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return "".join(str(((x >> i) & 1) + 2 * ((y >> i) & 1)) for i in range(z - 1, -1, -1))


def building_tiles(spec: dict, points: gpd.GeoDataFrame) -> list[str]:
    """Microsoft footprint tile URLs (zoom-9 quadkeys) covering the points."""
    links = pd.read_csv(_download(spec["links"], CACHE / "buildings" / "dataset-links.csv"), dtype=str)
    links = links[links.Location == "UnitedStates"]
    qk = {_quadkey(p.x, p.y, 9) for p in points.to_crs(4326).geometry}
    return links[links.QuadKey.isin(qk)].Url.tolist()


_FIRST_VERTEX = r'"coordinates":\s*\[\[\[\s*(-?[\d.]+),\s*(-?[\d.]+)'


def _tile_near(path: str, xy: np.ndarray, metric_crs: str, match_m: float, prefilter_m: float) -> gpd.GeoDataFrame:
    """Footprints in one tile within match_m of any point (xy in metric_crs).
    Only lines whose first vertex lies within prefilter_m of a point are
    parsed; a building wider than prefilter_m is the only thing that could slip."""
    lines = pd.read_csv(path, header=None, sep="\t", compression="gzip")[0]
    v = lines.str.extract(_FIRST_VERTEX).astype(float)
    first = gpd.GeoSeries(gpd.points_from_xy(v[0], v[1]), crs=4326).to_crs(metric_crs)
    pts = gpd.GeoSeries(gpd.points_from_xy(xy[:, 0], xy[:, 1]), crs=metric_crs)
    cand = np.unique(pts.buffer(prefilter_m).sindex.query(first, predicate="intersects")[0])
    if not len(cand):
        return gpd.GeoDataFrame(geometry=[], crs=metric_crs)
    g = gpd.GeoDataFrame.from_features([json.loads(x) for x in lines.iloc[cand]], crs=4326).to_crs(metric_crs)
    hit = np.unique(pts.buffer(match_m + 5).sindex.query(g.geometry, predicate="intersects")[0])
    return g.iloc[hit]


def footprints_near(spec: dict, points: gpd.GeoDataFrame, metric_crs: str, name: str) -> gpd.GeoDataFrame:
    """Footprints within match_m of any point, from the covering tiles
    (parsed in parallel). Cached per area name."""
    out = CACHE / "buildings" / f"near_facilities_{name}.parquet"
    if out.exists():
        return gpd.read_parquet(out)
    pts = points.to_crs(metric_crs)
    xy = np.column_stack([pts.geometry.x, pts.geometry.y])
    paths = []
    for url in building_tiles(spec, points):
        paths.append(str(_download(url, CACHE / "buildings" / f"{url.split('quadkey=')[1].split('/')[0]}.csv.gz")))
    with ProcessPoolExecutor(min(8, os.cpu_count() or 1)) as ex:
        keep = list(ex.map(_tile_near, paths, [xy] * len(paths), [metric_crs] * len(paths),
                           [spec["match_m"]] * len(paths), [spec["prefilter_m"]] * len(paths)))
    b = pd.concat([k for k in keep if len(k)], ignore_index=True).drop_duplicates(subset="geometry")
    b = gpd.GeoDataFrame(b[[c for c in ("height", "confidence") if c in b] + ["geometry"]], crs=metric_crs)
    out.parent.mkdir(parents=True, exist_ok=True)
    b.to_parquet(out)
    return b


