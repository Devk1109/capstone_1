"""Fit small physical navigation corrections to contrast edges near mapped coasts."""
from pathlib import Path
import json
import shutil

import cv2
import numpy as np
from PIL import Image
from scipy.optimize import minimize
from scipy.spatial import cKDTree

from .pass_geometry import generate, prepare_sample_geometry


COAST = Path(__file__).resolve().parents[1] / "UI/nocapp-add-on-work/data/ne_50m_coastline.geojson"
NAMES = ("time_offset_s", "along_track_km", "cross_track_scale", "roll_deg")
BASE = np.array([0., 0., 1., 0.])
# Search limits are engineering priors, independent of the four demo images.
RANGES = np.array([3., 6., .009, .28])
MAX_SHIFT_KM = 25.
CLIP_KM = 40.
EARTH_KM = 6371.0088


def _xyz(lat, lon):
    """3-D chord distance in km; accurate locally and continuous at 180 degrees."""
    lat, lon = np.radians(lat), np.radians(lon)
    return EARTH_KM * np.column_stack((np.cos(lat)*np.cos(lon), np.cos(lat)*np.sin(lon), np.sin(lat)))


def _edges(rgb, first, last):
    # HVCT JPEGs contain rendered colours, not calibrated NIR/IR bands. Suppress
    # bright neutral clouds and favour broad blue-water/land boundaries.
    crop = rgb[:, first:last+1]
    smooth = cv2.GaussianBlur(crop, (5,5), 1.2)
    hsv = cv2.cvtColor(smooth, cv2.COLOR_RGB2HSV)
    hue, sat, val = cv2.split(hsv)
    water = ((hue >= 82) & (hue <= 140) & (sat > 28)).astype("uint8")
    kernel = np.ones((5,5), np.uint8)
    water = cv2.morphologyEx(water, cv2.MORPH_OPEN, kernel)
    water = cv2.morphologyEx(water, cv2.MORPH_CLOSE, kernel)
    shoreline = cv2.morphologyEx(water, cv2.MORPH_GRADIENT, kernel)
    # For nearly monochrome channels, smooth-scale intensity edges are a
    # weaker proxy. The downstream displaced-coast test also applies to them.
    grey = cv2.cvtColor(smooth, cv2.COLOR_RGB2GRAY)
    edge = cv2.Canny(grey, 18, 45)
    proxy = "blue-water boundary and luminance gradient"
    if water.mean() > .01:
        chroma = cv2.Canny(cv2.GaussianBlur(sat,(5,5),1.), 12, 32)
        edge = (edge | chroma) * shoreline
    else:
        proxy = "luminance gradient; limited water colour"
    cloud = ((val > 195) & (sat < 40)).astype("uint8")
    edge[cv2.dilate(cloud,kernel) != 0] = 0
    edge[:4] = edge[-4:] = edge[:,:4] = edge[:,-4:] = 0
    rows, cols = np.nonzero(edge)
    return rows[::2], cols[::2]+first, proxy


def _coast_samples(record, alpha):
    """Sample approximately every 4 km along vectors inside the swath interior."""
    b = record["bounds"]
    west, east = b["west"], b["east"]
    north, south = b["north"], b["south"]
    center = (west+east)/2
    def my(y):
        return np.arcsinh(np.tan(np.radians(y)))
    coast = []
    for feature in json.loads(COAST.read_text(encoding="utf8"))["features"]:
        geometry = feature["geometry"]
        paths = geometry["coordinates"] if geometry["type"] == "MultiLineString" else [geometry["coordinates"]]
        for path in paths:
            xy = np.asarray(path, float)
            lon = np.degrees(np.unwrap(np.radians(xy[:,0])))
            lat = xy[:,1]
            if lat.min()>north or lat.max()<south:
                continue
            lon += 360*round((center-lon.mean())/360)
            for shift in (-360.,0.,360.):
                x = lon+shift
                if x.min()>east or x.max()<west:
                    continue
                length = np.r_[0., np.linalg.norm(np.diff(_xyz(lat,x),axis=0),axis=1).cumsum()]
                ticks = np.arange(2.,length[-1],4.)
                sx,sy = np.interp(ticks,length,x),np.interp(ticks,length,lat)
                px = np.floor((sx-west)/(east-west)*alpha.shape[1]).astype(int)
                py = np.floor((my(north)-my(sy))/(my(north)-my(south))*alpha.shape[0]).astype(int)
                inside = (px>=0)&(px<alpha.shape[1])&(py>=0)&(py<alpha.shape[0])
                ix = np.flatnonzero(inside)
                ix = ix[alpha[py[ix],px[ix]]>0]
                coast.extend(zip(sy[ix],sx[ix]))
    return np.asarray(coast).reshape(-1,2)


def refine(entry,tle,baseline_record,baseline_path,output_path):
    """Return the rendered record and serializable fit/validation diagnostics."""
    baseline_path, output_path = Path(baseline_path), Path(output_path)
    with Image.open(entry["image_path"]) as im:
        rgb = np.asarray(im.convert("RGB"))
    with Image.open(baseline_path) as im:
        alpha = np.asarray(im.getchannel("A"))
    alpha = cv2.erode(alpha, np.ones((13,13),np.uint8))
    reference = _coast_samples(baseline_record,alpha)
    first,last = baseline_record["georeference"]["active_columns"]
    if baseline_record["georeference"]["rotated_180"]:
        first,last = rgb.shape[1]-1-last,rgb.shape[1]-1-first
    rows,cols,proxy = _edges(rgb,first,last)
    diag = dict(accepted=False, reason="insufficient shoreline evidence", edge_proxy=proxy,
                metric="coast-to-edge directed mean chamfer in km, capped at 40 km",
                fit_bounds={name: [float(b-r), float(b+r)] for name,b,r in zip(NAMES,BASE,RANGES)},
                iterations=[],
                proposed=dict(zip(NAMES,BASE.tolist())), applied=dict(zip(NAMES,BASE.tolist())),
                holdout_before_km=None, holdout_after_km=None, train_before_km=None, train_after_km=None,
                max_proposed_displacement_km=None, displacement_limit_km=MAX_SHIFT_KM,
                high_error=True, reference_samples=len(reference), detected_edges=len(rows))
    def retain():
        if baseline_path.resolve()!=output_path.resolve():
            shutil.copyfile(baseline_path,output_path)
        result = dict(baseline_record,overlay_url="/mapped_overlays/"+output_path.name)
        result["georeference"] = dict(baseline_record["georeference"],mode="refined",correction_applied=False)
        return result,diag

    if len(rows)<50 or len(reference)<100:
        return retain()
    # Fixed train/holdout split in geographic blocks, with a border buffer.
    lat,lon = reference.T
    holdout = ((np.floor(lat/2)+2*np.floor(lon/2)).astype(int)%3)==0
    interior = np.minimum.reduce([lat%2,2-lat%2,lon%2,2-lon%2])>.12
    train = _xyz(lat[~holdout & interior],lon[~holdout & interior])
    test = _xyz(lat[holdout & interior],lon[holdout & interior])
    if min(len(train),len(test))<50:
        return retain()
    world = prepare_sample_geometry(entry,tle,rows,cols)
    xyz = _xyz(*world(*BASE))
    shoreline = cKDTree(_xyz(lat,lon))
    near = shoreline.query(xyz)[0] < CLIP_KM+MAX_SHIFT_KM
    rows, cols = rows[near], cols[near]
    if len(rows)<50:
        return retain()
    # Bound the computational budget without randomness or pass interaction.
    stride = max(1,len(rows)//8000)
    rows,cols = rows[::stride],cols[::stride]
    guard_rows,guard_cols = np.meshgrid(np.linspace(0,rgb.shape[0]-1,41),np.linspace(first,last,33))
    world = prepare_sample_geometry(entry,tle,np.r_[rows,guard_rows.ravel()],np.r_[cols,guard_cols.ravel()])
    origin = _xyz(*world(*BASE))
    def score(p, points):
        xyz = _xyz(*world(*p))
        tree = cKDTree(xyz[:len(rows)])
        d = tree.query(points)[0]
        return float(np.minimum(d,CLIP_KM).mean()),float(np.linalg.norm(xyz-origin,axis=1).max())

    before,_ = score(BASE,train)
    validation,_ = score(BASE,test)
    diag.update(train_before_km=before,train_after_km=before,holdout_before_km=validation,
                holdout_after_km=validation,train_samples=len(train),holdout_samples=len(test),
                candidate_edges=len(rows))
    if before >= CLIP_KM-1 or validation >= CLIP_KM-1:
        diag["reason"]="geometry outside coastline capture range or insufficient observable coast"
        return retain()

    def objective(q):
        loss,shift=score(BASE+q*RANGES,train)
        # Time and along-track terms are nearly collinear. Penalize net parameter
        # size; these fitted values cannot independently identify clock error.
        return loss+.16*float(q@q)+max(0.,shift-MAX_SHIFT_KM)*3

    def log(q):
        p=BASE+RANGES*q
        loss,shift=score(p,train)
        val_loss,_=score(p,test)
        diag["iterations"].append(dict(iteration=len(diag["iterations"]),train_km=loss,holdout_km=val_loss,
                                       max_shift_km=shift,parameters=dict(zip(NAMES,p.tolist()))))
    log(np.zeros(4))
    result=minimize(objective,np.zeros(4),method="Powell",bounds=[(-1,1)]*4,
                    callback=log,options=dict(maxiter=12,xtol=.015,ftol=.0005))
    p=BASE+RANGES*result.x
    train_fit,shift=score(p,train)
    test_fit,_=score(p,test)
    diag.update(proposed=dict(zip(NAMES,p.tolist())),proposed_train_km=train_fit,
                proposed_holdout_km=test_fit,max_proposed_displacement_km=shift,
                stop_reason=str(result.message),high_error=validation>10)
    # Baseline registration should outperform a displaced coast. Opposite
    # 35-km offsets quantify local background edge density on the held-out set.
    test_unit=test/np.linalg.norm(test,axis=1)[:,None]
    east=np.cross([0.,0.,1.],test_unit)
    east/=np.linalg.norm(east,axis=1)[:,None]
    clutter=min(score(p,test+sign*35*east)[0] for sign in (-1,1))
    diag["displaced_control_km"]=clutter
    reasons=[]
    if shift>MAX_SHIFT_KM: reasons.append("exceeds displacement tolerance")
    if before-train_fit<max(.25,before*.03): reasons.append("weak training improvement")
    if validation-test_fit<max(.25,validation*.03): reasons.append("weak held-out improvement")
    if test_fit>10: reasons.append("large held-out residual")
    if clutter-test_fit<1: reasons.append("ambiguous shoreline compared with displaced coast")
    if reasons:
        diag["reason"]=", ".join(reasons)
        return retain()
    final=generate(entry,tle,output_path,**dict(zip(NAMES,p.tolist())))
    final["georeference"].update(mode="refined",correction_applied=True)
    diag.update(accepted=True,reason="passes held-out and displacement checks",applied=dict(zip(NAMES,p.tolist())),
                train_after_km=train_fit,holdout_after_km=test_fit,high_error=False)
    return final,diag
