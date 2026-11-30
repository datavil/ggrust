//! `grid::png_with_tooltips`: a PNG and its hover payload from one build
//! (`ggrust.export.to_png_with_tooltips`).

#![allow(clippy::unwrap_used)]

use std::sync::Arc;

use arrow_array::{ArrayRef, Float64Array, RecordBatch, StringArray};
use ggrust_core::data::DataFrame;
use ggrust_core::grid::{build_figure, png_with_tooltips};
use ggrust_core::render::{SCREEN_DPI, to_png};
use ggrust_core::spec::Figure;
use serde_json::Value;

fn frame() -> DataFrame {
    let batch = RecordBatch::try_from_iter(vec![
        (
            "x",
            Arc::new(Float64Array::from(vec![1.0, 2.0, 3.0])) as ArrayRef,
        ),
        ("y", Arc::new(Float64Array::from(vec![10.0, 30.0, 20.0]))),
        ("name", Arc::new(StringArray::from(vec!["a", "b", "c"]))),
    ])
    .unwrap();
    DataFrame::new(batch.schema(), vec![batch]).unwrap()
}

fn figure(layer: &str) -> Figure {
    let json = format!(
        r#"{{"kind":"plot","data":{{"frame":0}},"mapping":{{"x":"x","y":"y"}},
            "ggsize":{{"width":400,"height":300}},"layers":[{layer}]}}"#
    );
    Figure::from_json(&json).unwrap()
}

fn payload(layer: &str) -> Value {
    let (_, json, _) = png_with_tooltips(&figure(layer), &[frame()], 1.0, SCREEN_DPI).unwrap();
    serde_json::from_str(&json).unwrap()
}

/// The decoded pixels of a PNG: width, height and RGBA bytes.
fn pixels(png: &[u8]) -> (u32, u32, Vec<u8>) {
    let mut reader = png::Decoder::new(std::io::Cursor::new(png))
        .read_info()
        .unwrap();
    let mut buffer = vec![0; reader.output_buffer_size().unwrap()];
    let info = reader.next_frame(&mut buffer).unwrap();
    buffer.truncate(info.buffer_size());
    (info.width, info.height, buffer)
}

#[test]
fn the_png_is_the_plain_render_and_the_targets_match_its_size() {
    // A color legend: the interactive build tags marks by key, which must not
    // change a pixel.
    let layer = r#"{"geom":"point","mapping":{"color":"name"},"size":6}"#;
    let (png, json, _) = png_with_tooltips(&figure(layer), &[frame()], 2.0, SCREEN_DPI).unwrap();
    let plain = build_figure(&figure(layer), &[frame()]).unwrap();
    let expected = to_png(&plain.scene, 2.0).unwrap();
    assert_eq!(pixels(&png), pixels(&expected));
    let (width, height, _) = pixels(&png);
    assert_eq!((width, height), (800, 600));
    let value: Value = serde_json::from_str(&json).unwrap();
    let panel = value["layers"][0]["panel"].as_array().unwrap();
    let right = panel[0].as_f64().unwrap() + panel[2].as_f64().unwrap();
    assert!(
        right <= 400.0,
        "targets are in layout pixels, not device pixels"
    );
}

#[test]
fn point_targets_lie_in_the_panel_and_carry_each_rows_text() {
    let value = payload(r#"{"geom":"point","tooltips":{"lines":["@name"]}}"#);
    let layers = value["layers"].as_array().unwrap();
    assert_eq!(layers.len(), 1);
    let layer = &layers[0];
    assert_eq!(layer["lookup"], "nearest");
    let targets = &layer["targets"];
    assert_eq!(targets["kind"], "points");
    let panel: Vec<f64> = layer["panel"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_f64().unwrap())
        .collect();
    let xs = targets["x"].as_array().unwrap();
    let ys = targets["y"].as_array().unwrap();
    assert_eq!(xs.len(), 3);
    for (x, y) in xs.iter().zip(ys) {
        let (x, y) = (x.as_f64().unwrap(), y.as_f64().unwrap());
        assert!(
            x >= panel[0] && x <= panel[0] + panel[2],
            "x {x} outside {panel:?}"
        );
        assert!(
            y >= panel[1] && y <= panel[1] + panel[3],
            "y {y} outside {panel:?}"
        );
    }
    // x grows with the data; y is flipped (pixels grow down)
    assert!(xs[0].as_f64() < xs[2].as_f64());
    assert!(ys[1].as_f64() < ys[2].as_f64());
    // the user line names each row
    let line = &layer["lines"][0];
    let codes: Vec<i64> = line["codes"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| c.as_i64().unwrap())
        .collect();
    let values = line["values"].as_array().unwrap();
    let texts: Vec<&str> = codes
        .iter()
        .map(|&c| values[c as usize].as_str().unwrap())
        .collect();
    assert_eq!(texts, ["a", "b", "c"]);
}

#[test]
fn tooltips_none_gives_no_layers() {
    let value = payload(r#"{"geom":"point","tooltips":"none"}"#);
    assert_eq!(value["layers"].as_array().unwrap().len(), 0);
}
