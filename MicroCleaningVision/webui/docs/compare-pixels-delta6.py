"""Compare settled, paired screenshots; mask only declared opacity and live-clock regions."""
import hashlib
import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

docs = Path(__file__).resolve().parent
qa = json.loads((docs / 'interactions-delta6.json').read_text(encoding='utf-8'))
results = []
for pair in qa['comparisons']:
    before = Image.open(docs / pair['files']['before']).convert('RGB')
    after = Image.open(docs / pair['files']['after']).convert('RGB')
    control = Image.open(docs / pair['files']['opacityControl']).convert('RGB')
    assert before.size == after.size == (1920, 1080)
    delta = ImageChops.difference(before, after)
    changed = sum(pixel != (0, 0, 0) for pixel in delta.getdata())
    control_delta = ImageChops.difference(before, control)
    approved_opacity = sum(pixel != (0, 0, 0)
                           for pixel in ImageChops.difference(after, control).getdata())
    allowed = Image.new('1', before.size)
    clocks = Image.new('1', before.size)
    draw = ImageDraw.Draw(allowed)
    for region in pair['allowedPixelRegions']:
        x, y, w, h = region['rect']
        # Include antialiased edge pixels of the same declared control.
        draw.rectangle((math.floor(x)-1, math.floor(y)-1,
                        math.ceil(x+w)+1, math.ceil(y+h)+1), fill=1)
        if region['kind'] != 'disabled-opacity-42-to-55':
            ImageDraw.Draw(clocks).rectangle((math.floor(x)-1, math.floor(y)-1,
                                             math.ceil(x+w)+1, math.ceil(y+h)+1), fill=1)
    delta.paste((0, 0, 0), mask=allowed)
    control_delta.paste((0, 0, 0), mask=clocks)
    unexpected = sum(pixel != (0, 0, 0) for pixel in delta.getdata())
    max_channel_delta = max((max(pixel) for pixel in delta.getdata()), default=0)
    results.append({'screen': pair['label'], 'files': pair['files'],
                    'layout_styles_copy_equal': pair['layoutEqual'],
                    'changed_pixels': changed, 'unexpected_pixels': unexpected,
                    'approved_opacity_pixels': approved_opacity,
                    'maximum_remaining_channel_delta': max_channel_delta,
                    'control_difference_pixels': sum(pixel != (0, 0, 0) for pixel in control_delta.getdata()),
                    'allowed_regions': pair['allowedPixelRegions']})
output = {'baseCommit': 'ca67322', 'comparison': 'same Mock state, exact baseline Git assets vs final UI',
          'screens': results, 'unexpected_pixels': sum(r['unexpected_pixels'] for r in results)}
output['layout_styles_copy_equal'] = all(r['layout_styles_copy_equal'] for r in results)
output['strictAcceptance'] = 'PASS' if output['unexpected_pixels'] == 0 else 'REVIEW_REQUIRED'
(docs / 'pixel-comparison-delta6.json').write_text(json.dumps(output, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
print(json.dumps(output, ensure_ascii=False, indent=2))
assert output['unexpected_pixels'] == 0, 'Unexpected settled pixel differences: inspect evidence before acceptance'
