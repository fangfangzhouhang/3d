"""Independent synthetic micrographs. Labels are not part of the scan."""
import numpy as np


from demo.xy_scan import plan_scan, execute_scan

CASES = ("texture", "subpixel", "periodic", "blank", "outlier", "missing")


def _scene(rng, h, w, kind):
    y, x = np.ogrid[:h, :w]
    if kind == "periodic":
        return (130 + 24*np.cos(x*np.pi/4) + 19*np.sin(y*np.pi/5)).astype(np.float32)
    if kind == "blank":
        return np.full((h,w),130,dtype=np.float32)
    # Three spatial scales and raised/etched microstructures at random angles.
    spectrum = np.fft.rfft2(rng.normal(size=(h,w)))
    f2 = np.fft.fftfreq(h)[:,None]**2 + np.fft.rfftfreq(w)[None,:]**2
    canvas = np.full((h,w),130,dtype=np.float32)
    for sigma, contrast in [(1.25,15.5),(4.6,7.0),(42,5.0)]:
        field = np.fft.irfft2(spectrum*np.exp(-2*np.pi**2*sigma**2*f2),s=(h,w),axes=(0,1))
        canvas += (field-field.mean())*(contrast/field.std())
    for _ in range(h*w//2600):
        cy, cx = rng.integers(0, [h,w])
        a,b = rng.uniform(6,31),rng.uniform(2,6)
        theta = rng.uniform(0, np.pi)
        c,s = np.cos(theta),np.sin(theta)
        ys,xs = slice(max(cy-35,0),cy+36),slice(max(cx-35,0),cx+36)
        u,v = x[:,xs]-cx, y[ys,:]-cy
        d = np.hypot((u*c-v*s)/a,(u*s+v*c)/b)
        canvas[ys,xs] += rng.choice([-1.,1.])*rng.uniform(15,38)*np.clip((1-d)*3,0,1)
    return canvas.clip(24,225)


def generate(root, kind="texture", *, seed=137, n=3, overlap=.25, jitter=5,
             outlier=65, noise=2.3, shading=True):
    """Return scan result, geometry labels dict, unlit ground truth (array, with margin)."""
    if kind not in CASES or n not in (2,3):
        raise ValueError("unknown case or unsupported grid")
    w,h = 480,320
    pitch = 1/640
    fx,fy = w*pitch, h*pitch
    plan = plan_scan(fx*(1-overlap)*(n-.5), fy*(1-overlap)*(n-.5),
                     overlap=overlap, field_width_mm=fx,field_height_mm=fy,
                     frame_width_px=w,frame_height_px=h,pixel_pitch_mm=pitch,steps_per_mm=1/(pitch * 2))
    assert plan.columns == plan.rows == n
    pad = int(np.ceil(max(abs(outlier), jitter)))+3
    rng, geometry, sensor = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(3)]
    world = _scene(rng,plan.height_px+2*pad, plan.width_px+2*pad, kind)
    shifts = geometry.integers(-jitter, jitter+1, size=(plan.total,2)).astype(float)
    if kind == "subpixel":
        shifts += geometry.uniform(-.45,.45,shifts.shape)
    shifts[0] = 0
    if kind == "outlier":
        shifts[1] = (outlier,0)
    yy,xx = np.ogrid[-1:1:h*1j,-1:1:w*1j]
    # Nonuniform field fixed in camera coordinates. Corner factors range .68-.85.
    ring = 1 - .11*(xx**2 + yy**2) + .055*xx - .025*yy + .018*xx*yy
    gains = sensor.uniform(.92,1.08,plan.total)
    bias = sensor.uniform(-6,6,plan.total)
    labels = {"case":kind,"seed":seed,"size":[w,h],"margin":pad,
              "synthetic_only":True,"noise_sigma":noise,"shading":shading,"tiles":[], "edges":[]}
    locations = {}
    for t in plan.tiles:
        true = shifts[t.index] + [t.left_px,t.top_px]
        locations[t.row,t.column] = t.index
        labels["tiles"].append(dict(index=t.index, nominal=[t.left_px,t.top_px],
                                    correction=shifts[t.index].tolist(), true=true.tolist(),
                                    missing=kind=="missing" and (t.row,t.column)==(1,1),
                                    gain=float(gains[t.index]) if shading else 1.0,
                                    bias=float(bias[t.index]) if shading else 0.0))
    for t in plan.tiles:
        a = t.index
        for pos in [(t.row,t.column+1),(t.row+1,t.column)]:
            if pos not in locations:
                continue
            b = locations[pos]
            ta,tb = labels["tiles"][a], labels["tiles"][b]
            expected = "measure"
            if ta["missing"] or tb["missing"]:
                expected = "skip"
            elif kind in ("blank","periodic") or (kind=="outlier" and 1 in (a,b)):
                expected = "reject"
            labels["edges"].append(dict(a=a,b=b,expected=expected,
                                        correction=(shifts[b]-shifts[a]).tolist(),
                                        delta=(np.array(tb["true"])-ta["true"]).tolist()))

    def capture(tile):
        spec = labels["tiles"][tile.index]
        if spec["missing"]:
            return None
        x,y = np.array(spec["true"])+pad
        ix,iy = int(x),int(y)
        u,v = x-ix,y-iy
        p = world[iy:iy+h+1,ix:ix+w+1]
        image = ((1-u)*(1-v)*p[:-1,:-1] + u*(1-v)*p[:-1,1:] +
                 (1-u)*v*p[1:,:-1] + u*v*p[1:,1:])
        if shading:
            image = image * ring * spec["gain"] + spec["bias"]
        return np.clip(np.rint(image+sensor.normal(0,noise,(h,w))),0,255).astype(np.uint8)

    result = execute_scan(plan, root/"scan", move_to=lambda _: True, capture=capture)
    assert result.manifest["frame_count"]==plan.total - int(kind=="missing")
    assert not result.manifest["physical_effect_verified"]
    return result, labels, world
