"""Independent NOAA APT line navigation and Web Mercator inverse mapping.

Input is WXtoImg's 1040-column channel, its documented central 940-column
crop, or the 909 Earth-view samples. Coordinates and velocities use km and
km/s until the final map projection (metres). Leaflet bounds are pixel edges.
"""
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

import cv2
import numpy as np
from PIL import Image

from component2_calculation.coordinate_conversion import eci_to_ecef
from component2_calculation.geolocation_service import orbital_frame
from component2_calculation.sgp4_propagation import propagate_satellite
from component2_calculation.wgs84_earth import (
    WGS84_SEMI_MAJOR_KM as A, WGS84_SEMI_MINOR_KM as B,
    WGS84_FIRST_ECCENTRICITY_SQUARED as E2,
)


from .image_scan_calibration import ANGLES, LAYOUT, WORDS

R = 6378137.0
RATE = 2.0


def _unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def _line_frames(tle, start, height, time_offset_s, along_track_km):
    pos, vel = [], []
    for row in range(height):
        time = start + timedelta(seconds=time_offset_s + row / RATE)
        p, v = eci_to_ecef(*propagate_satellite(tle.line1, tle.line2, time), time)
        pos.append(p)
        vel.append(v)
    pos, vel = np.array(pos), np.array(vel)
    down, cross, along, lat, lon = orbital_frame(pos, vel)
    pos += along_track_km * along
    north = np.column_stack((-np.sin(lat)*np.cos(lon), -np.sin(lat)*np.sin(lon), np.cos(lat)))
    east = np.column_stack((-np.sin(lon), np.cos(lon), np.zeros_like(lon)))
    mid = height // 2
    vn = np.dot(north[mid], vel[mid])
    ve = np.dot(east[mid], vel[mid])
    heading = float(np.degrees(np.arctan2(ve, vn)) % 360)
    speed = float(np.hypot(vn, ve) * A / np.linalg.norm(pos[mid]))
    return pos, down, cross, along, heading, speed, bool(vn > 0)


def _dense_grid(pos, down, cross, angles):
    """Intersect every pixel centre ray; allocate only a small ray block."""
    height, width = len(pos), len(angles)
    lat, lon = np.empty((height, width)), np.empty((height, width))
    axes = np.array([A, A, B])
    for i in range(0, height, 32):
        rows = slice(i, min(i + 32, height))
        look = (down[rows,None,:] * np.cos(angles)[None,:,None] +
                cross[rows,None,:] * np.sin(angles)[None,:,None])
        p = pos[rows,None,:] / axes
        q = look / axes
        aa = np.sum(q*q, axis=-1)
        bb = np.sum(p*q, axis=-1)
        cc = np.sum(p*p, axis=-1) - 1
        discriminant = bb*bb-aa*cc
        if np.any(discriminant < 0) or np.any(bb >= 0):
            raise ValueError("An active-video ray misses the forward WGS-84 surface.")
        dist = cc / (-bb + np.sqrt(discriminant))
        x,y,z = np.moveaxis(pos[rows,None,:] + look * dist[:,:,None], -1, 0)
        lat[rows] = np.arctan2(z, (1.-E2)*np.hypot(x,y))
        lon[rows] = np.arctan2(y,x)
    lon = np.unwrap(lon, axis=1)
    offsets = np.unwrap(lon[:,width//2]) - lon[:,width//2]
    lon += offsets[:,None]
    lon -= 2*np.pi*np.floor((lon[height//2,width//2]+np.pi)/(2*np.pi))
    return lat, lon


def _earth_points(latitude, longitude):
    sin_lat, cos_lat = np.sin(latitude), np.cos(latitude)
    n = A / np.sqrt(1.-E2*sin_lat**2)
    x = n*cos_lat*np.cos(longitude)
    y = n*cos_lat*np.sin(longitude)
    z = np.broadcast_to(n*(1.-E2)*sin_lat, x.shape)
    return np.stack((x,y,z), axis=-1)


def _inverse_map(rgb, pos, down, cross, along, angles, bounds_xy, shape):
    """Solve the crossing time of each target point's scan plane by bisection."""
    h,w = shape
    left,bottom,right,top = bounds_xy
    longitude = (left+(np.arange(w)+0.5)*(right-left)/w)[None,:]/R
    latitude = np.arctan(np.sinh((top-(np.arange(h)+0.5)*(top-bottom)/h)/R))
    rgba = np.empty((h,w,4), np.uint8)
    cols = np.arange(len(angles))
    for first in range(0,h,32):
        block = slice(first,min(h,first+32))
        ground = _earth_points(latitude[block,None],longitude)
        def distance(rows):
            return np.sum((ground-pos[rows])*along[rows],axis=-1)
        low = np.zeros(ground.shape[:2],dtype=np.int32)
        high = np.full_like(low,len(pos)-1)
        valid = (distance(low)>=-1e-7) & (distance(high)<=1e-7)
        while np.any(high-low>1):
            mid = (high+low)//2
            later = distance(mid)>0
            low = np.where(later,mid,low)
            high = np.where(later,high,mid)
        d0,d1 = distance(low),distance(high)
        f = np.clip(np.divide(d0,d0-d1,out=np.zeros_like(d0),where=abs(d0-d1)>1e-10),0,1)
        direction = ground-(pos[low]+f[:,:,None]*(pos[high]-pos[low]))
        boresight = down[low]+f[:,:,None]*(down[high]-down[low])
        scan_axis = cross[low]+f[:,:,None]*(cross[high]-cross[low])
        theta = np.arctan2(np.sum(direction*scan_axis,axis=-1),np.sum(direction*boresight,axis=-1))
        valid &= (theta>=angles[0]) & (theta<=angles[-1])
        sx = np.interp(theta,angles,cols).astype('float32')
        sy = (low+f).astype('float32')
        colors = cv2.remap(rgb,sx,sy,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        rgba[block,:,:3] = np.where(valid[:,:,None],colors,0)
        rgba[block,:,3] = valid.astype(np.uint8)*255
    if not np.any(rgba[:,:,3]):
        raise ValueError("Swath produced an empty alpha mask.")
    return rgba


def generate(entry, tle, output_path, *, time_offset_s=0., along_track_km=0.,
             cross_track_scale=1., roll_deg=0., max_side=1400, orientation='north-up'):
    """Render one pass. Start time always comes from the caller's existing reader."""
    if orientation not in ('north-up','acquisition'):
        raise ValueError("orientation must be north-up or acquisition")
    start = entry['start_time']
    with Image.open(entry['image_path']) as image:
        width,height = image.size
        rgb = np.asarray(image.convert('RGB'))
    if height < 2 or max_side < 2 or cross_track_scale <= 0:
        raise ValueError("Invalid image height, output size or scan-angle scale")
    if width not in LAYOUT:
        raise ValueError(f"No verified APT calibration for {width}-column image")
    first,last,word0 = LAYOUT[width]
    pos,down,cross,along,heading,speed,ascending = _line_frames(
        tle,start,height,time_offset_s,along_track_km)
    flipped = ascending and orientation == 'north-up'
    # Undo a decoder's north-up rotation before applying transmission-column
    # calibration. A raw acquisition-order export needs no rotation.
    if flipped:
        rgb = rgb[::-1,::-1]
    rgb = np.ascontiguousarray(rgb[:,first:last+1])
    words = np.arange(rgb.shape[1])+word0
    angles = np.radians(np.interp(words,WORDS,ANGLES)*cross_track_scale+roll_deg)
    lat,lon = _dense_grid(pos,down,cross,angles)
    limit = np.radians(85.0511287798)
    if np.all(lat>limit) or np.all(lat < -limit):
        raise ValueError("Footprint outside Web Mercator latitude coverage")
    # Padding by half a pixel makes output bounds describe exterior edges.
    x0,x1 = R*lon.min(), R*lon.max()
    y0,y1 = R*np.arcsinh(np.tan(np.clip([lat.min(),lat.max()],-limit,limit)))
    if x1<=x0 or y1<=y0: raise ValueError("Degenerate Web Mercator extent")
    pixel = max(x1-x0,y1-y0)/(max_side-1)
    w = int(np.ceil((x1-x0)/pixel))+1
    h = int(np.ceil((y1-y0)/pixel))+1
    left,top = x0-pixel/2,y1+pixel/2
    right,bottom = left+w*pixel,top-h*pixel
    rgba = _inverse_map(rgb,pos,down,cross,along,angles,(left,bottom,right,top),(h,w))
    path = Path(output_path)
    path.parent.mkdir(parents=True,exist_ok=True)
    Image.fromarray(rgba).save(path)
    rows = np.unique(np.r_[np.arange(0,height,16),height-1])
    cols = np.unique(np.r_[np.arange(0,len(words),16),len(words)-1])
    perimeter = ([(0,c) for c in cols]+[(r,len(words)-1) for r in rows[1:]]
                 +[(height-1,c) for c in cols[-2::-1]]+[(r,0) for r in rows[-2::-1]])
    footprint = [[float(np.degrees(lat[r,c])),float(np.degrees(lon[r,c]))] for r,c in perimeter]
    r,c = height//2, int(np.argmin(np.abs(words - 454)))
    bounds = dict(west=float(np.degrees(left/R)),east=float(np.degrees(right/R)),
                  north=float(np.degrees(np.arctan(np.sinh(top/R)))),
                  south=float(np.degrees(np.arctan(np.sinh(bottom/R)))))
    return dict(id=entry['id'],name=entry['name'],image_url=entry['image_url'],satellite='NOAA-19',
                overlay_url='/mapped_overlays/'+quote(path.name),bounds=bounds,footprint=footprint,
                overlay_resolution=[w,h],source_resolution=[width,height],line_rate=RATE,
                heading_deg=heading,ground_speed_km_s=speed,pass_direction='ascending' if ascending else 'descending',
                start_time_utc=start.isoformat(),tle_epoch_utc=tle.epoch.isoformat(),
                tle_age_seconds=(start-tle.epoch).total_seconds(),tle_line1=tle.line1,tle_line2=tle.line2,
                center_point=dict(row=height-1-r if flipped else r,column=width-1-first-c if flipped else first+c,
                                  latitude=float(np.degrees(lat[r,c])),longitude=float((np.degrees(lon[r,c])+180)%360-180),
                                  timestamp_utc=(start+timedelta(seconds=time_offset_s+r/RATE)).isoformat()),
                georeference=dict(mode='sensor',datum='WGS84',projection='EPSG:3857',
                                  decoder_orientation=orientation,rotated_180=bool(flipped),
                                  active_columns=[first,last],time_offset_s=time_offset_s,
                                  along_track_km=along_track_km,cross_track_scale=cross_track_scale,roll_deg=roll_deg))



def prepare_sample_geometry(entry, tle, source_rows, source_cols, *, orientation='north-up', time_margin_s=10.):
    """Prepare a sparse physical ray model for fitting without repropagating.

    Input coordinates reference the original decoded image. Orbit and attitude
    states are tabulated every 0.5 s with a configurable time guard at each end. Angles
    and ellipsoid intersections are recomputed for each candidate.
    """
    height,width = entry['height'],entry['width']
    if width not in LAYOUT or orientation not in ('north-up','acquisition'):
        raise ValueError("Unsupported input layout or orientation")
    first,last,word0 = LAYOUT[width]
    rows,cols = np.broadcast_arrays(np.asarray(source_rows,float),np.asarray(source_cols,float))
    if not np.isfinite(time_margin_s) or not 0 < time_margin_s <= 120:
        raise ValueError('Timing diagnostic margin must be within (0, 120] seconds')
    pad = int(np.ceil(time_margin_s * RATE))
    pos,down,cross,along,_,_,ascending = _line_frames(
        tle,entry['start_time'],height+2*pad,-pad/RATE,0.)
    if ascending and orientation=='north-up':
        rows,cols = height-1-rows,width-1-cols
    if np.any((rows<0)|(rows>height-1)|(cols<first)|(cols>last)):
        raise ValueError("Sample pixel is outside active video")
    base_angle = np.interp(cols-first+word0,WORDS,ANGLES)
    axes = np.array([A,A,B])

    def evaluate(time_offset_s,along_track_km,cross_track_scale,roll_deg):
        if abs(time_offset_s)>pad/RATE or cross_track_scale<=0:
            raise ValueError("Offset exceeds tabulated time span or scale is nonpositive")
        time_index = rows+pad+time_offset_s*RATE
        i = np.minimum(np.floor(time_index).astype(int),len(pos)-2)
        f = (time_index-i)[...,None]
        def interpolate(states):
            return states[i]+f*(states[i+1]-states[i])
        sat = interpolate(pos)+along_track_km*_unit(interpolate(along))
        theta = np.radians(base_angle*cross_track_scale+roll_deg)[...,None]
        look = _unit(np.cos(theta)*interpolate(down)+np.sin(theta)*interpolate(cross))
        p,q = sat/axes,look/axes
        aa = np.sum(q*q,axis=-1)
        bb = np.sum(p*q,axis=-1)
        cc = np.sum(p*p,axis=-1)-1.
        disc = bb*bb-aa*cc
        if np.any(disc<0) or np.any(bb>=0):
            raise ValueError("Sample ray misses Earth")
        xyz = sat+(cc/(-bb+np.sqrt(disc)))[...,None]*look
        x,y,z = np.moveaxis(xyz,-1,0)
        return np.degrees(np.arctan2(z,(1.-E2)*np.hypot(x,y))),np.degrees(np.arctan2(y,x))

    return evaluate
