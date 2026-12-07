Usage Examples
Desktop GUI:

Bash
python magic_video_colorizer.py
CLI Batch Conversion with .png / .jpg Reference Pictures:

Bash
python magic_video_colorizer.py -i bw_movie.mp4 -o color_movie.mp4 -r ref_scene1.png ref_scene2.jpg --vibrancy 1.26 --ref-strength 0.50
FastAPI Endpoint (POST /colorize):

Bash
curl -X POST "http://127.0.0.1:8000/colorize" \
  -F "video=@bw_movie.mp4" \
  -F "references=@ref1.png" \
  -F "references=@ref2.jpg" \
  -F "vibrancy=1.26" \
  -F "ref_strength=0.50" \
  --output color_movie.mp4

Automatic Full-Color Movie Run
Bash
python magic_video_colorizer_2.py -i bw_movie.mp4 -o vibrant_color_movie.mp4 -r ref1.png ref2.jpg
