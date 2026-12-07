"""Tiny text and raster PDF builders. Every value is invented for tests."""

MATCH = ("Amount paid: INR 499.00", "Payment reference: 000123")


def pdf_bytes(
    *pages: tuple[str, ...], image_only: bool = False, raster_pbm: bytes | None = None
) -> bytes:
    image_only = image_only or raster_pbm is not None
    if image_only:
        pages = ((),)
    page_ids = " ".join(f"{4 + 2 * index} 0 R" for index in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{page_ids}] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    if image_only:
        width, height = 2, 2
        color_space = "/DeviceRGB /BitsPerComponent 8"
        pixels = b"FFFFFF000000000000FFFFFF>"
        if raster_pbm is not None:
            magic, dimensions, bitmap = raster_pbm.split(b"\n", 2)
            width, height = (int(value) for value in dimensions.split())
            if magic != b"P4" or len(bitmap) != ((width + 7) // 8) * height:
                raise ValueError("Expected a packed P4 bitmap with a two-line header")
            color_space = "/DeviceGray /BitsPerComponent 1 /Decode [1 0]"
            pixels = bitmap.hex().encode("ascii") + b">"
        image = (
            (
                f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} "
                f"/ColorSpace {color_space} /Filter /ASCIIHexDecode "
                f"/Length {len(pixels)} >>\nstream\n"
            ).encode()
            + pixels
            + b"\nendstream"
        )
    for index, lines in enumerate(pages):
        content_id = 5 + 2 * index
        resources = "/XObject << /Sample 6 0 R >>" if image_only else "/Font << /F1 3 0 R >>"
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << {resources} >> /Contents {content_id} 0 R >>"
            ).encode()
        )
        commands = ["BT /F1 12 Tf 40 740 Td 18 TL"]
        for line in lines:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            commands.append(f"({escaped}) Tj T*")
        commands.append("ET")
        stream = "\n".join(commands)
        if image_only:
            display_width, display_height, y = (100, 100, 550)
            if raster_pbm is not None:
                display_width, display_height, y = width, height, 620
            stream = f"q {display_width} 0 0 {display_height} 40 {y} cm /Sample Do Q"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream".encode())
    if image_only:
        objects.append(image)

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(pdf)
