"""Extract the default-width, default-height line from the project's gvar table."""
import struct

from fontTools.ttLib.tables.DefaultTable import DefaultTable
from fontTools.ttLib.tables._g_v_a_r import table__g_v_a_r
from fontTools.varLib import instancer


def shared_points_end(data, pos):
    count = data[pos]
    pos += 1
    if count & 128:
        count = ((count & 127) << 8) | data[pos]
        pos += 1
    while count > 0:
        control = data[pos]
        run = (control & 127) + 1
        pos += 1 + run * (2 if control & 128 else 1)
        count -= run
    assert count == 0
    return pos


def keep_weight_tuples(data, shared, weight_indices):
    if not data:
        return b""
    flags, data_start = struct.unpack_from(">HH", data)
    cursor = 4
    pos = shared_points_end(data, data_start) if flags & 0x8000 else data_start
    output = bytearray(data[data_start:pos])
    headers = bytearray()
    kept = 0
    for _ in range(flags & 0x0fff):
        size, code = struct.unpack_from(">HH", data, cursor)
        cursor += 4
        if code & 0x8000:
            peak = struct.unpack_from(">hhh", data, cursor)
            cursor += 6
        else:
            peak = shared[code & 0x0fff]
        support = b""
        if code & 0x4000:
            start = struct.unpack_from(">hhh", data, cursor)
            end = struct.unpack_from(">hhh", data, cursor + 6)
            cursor += 12
            for low, center, high in zip(start, peak, end):
                assert low <= center <= high and (not center or not low < 0 < high)
            support = struct.pack(">hh", start[0], end[0])
        if peak[1:] == (0, 0):
            # The other tuples have zero support everywhere on this slice.
            # Retain the encoded point numbers and x/y deltas, including phantoms.
            shared_index = weight_indices[peak[0]]
            headers.extend(struct.pack(">HH", size, (code & 0x6000) | shared_index))
            headers.extend(support)
            output.extend(data[pos:pos+size])
            kept += 1
        pos += size
    assert cursor == data_start and len(data)-pos in (0, 1)
    if not kept:
        return b""
    block = struct.pack(">HH", (flags & 0x8000) | kept, 4+len(headers)) + headers + output
    return block + (b"\0" if len(block) % 2 else b"")


def weight_only(font):
    tags = [axis.axisTag for axis in font["fvar"].axes]
    if tags != ["wght", "wdth", "HGHT"]:
        raise ValueError(f"Expected the JamoWeave three-axis model, got {tags}")
    raw = font.reader["gvar"]
    major, minor, axes, shared_count, shared_start, glyph_count, flags, start = struct.unpack_from(">HHHHIHHI", raw)
    assert (major, minor, axes) == (1, 0, 3)
    shared = list(struct.iter_unpack(">hhh", raw[shared_start:shared_start+6*shared_count]))
    weights = [peak[0] for peak in shared if peak[1:] == (0, 0)]
    indices = {peak: i for i, peak in enumerate(weights)}
    old_offsets = table__g_v_a_r.decompileOffsets_(raw[20:], flags & 1, glyph_count)
    new_offsets = []
    payload = bytearray()
    for a, b in zip(old_offsets, old_offsets[1:]):
        new_offsets.append(len(payload))
        payload.extend(keep_weight_tuples(raw[start+a:start+b], shared, indices))
    new_offsets.append(len(payload))
    index, flags = table__g_v_a_r.compileOffsets_(new_offsets)
    shared_start = 20+len(index)
    peaks = struct.pack(">"+str(len(weights))+"h", *weights)
    header = struct.pack(">HHHHIHHI", 1, 0, 1, len(weights), shared_start, glyph_count, flags, shared_start+len(peaks))
    result = DefaultTable("gvar")
    result.data = header + index + peaks + payload
    font["gvar"] = result

    limits = instancer.AxisLimits({"wdth": 100, "HGHT": 100}).limitAxesAndPopulateDefaults(font)
    instancer.instantiateHVAR(font, limits.normalize(font))
    instancer.instantiateAvar(font, limits)
    instancer.instantiateFvar(font, limits)
    stat = font["STAT"].table
    stat.DesignAxisRecord.Axis = [a for a in stat.DesignAxisRecord.Axis if a.AxisTag == "wght"]
    stat.DesignAxisCount = 1
    stat.AxisValueArray.AxisValue = [a for a in stat.AxisValueArray.AxisValue if a.AxisIndex == 0]
    stat.AxisValueCount = len(stat.AxisValueArray.AxisValue)
    assert len(font["fvar"].instances) == 9
