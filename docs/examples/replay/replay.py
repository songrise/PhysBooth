from physbooth import replay, visualize

report = replay(rec.path, "repeat")
print(report["metadata_match"], report["pixel_exact"])
page = visualize(rec.path, "compare.html", comparison="repeat")
print(page.resolve())
