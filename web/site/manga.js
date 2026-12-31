// Redraws a picture or a video as black and white manga, with ink lines and dots.
// It runs on the graphics chip (WebGL), so it keeps up while the video plays.

const CORNERS = `
  attribute vec2 corner;
  varying vec2 at;
  void main() { at = vec2(corner.x, 1.0 - corner.y); gl_Position = vec4(corner * 2.0 - 1.0, 0.0, 1.0); }`;

const INK = `
  precision highp float;
  varying vec2 at;
  uniform sampler2D picture;
  uniform vec2 crop, shift;      // which part of the picture to show
  uniform vec2 dot_at;           // one screen pixel, as a part of the picture
  uniform float size, bright, one_colour, dots;
  uniform vec3 ink;              // black, or the pink and purple of the Shoujo look

  float grey(vec2 p) {
    vec3 c = texture2D(picture, p).rgb;
    float plain = dot(c, vec3(0.299, 0.587, 0.114));
    float strongest = max(c.r, max(c.g, c.b));
    float g = mix(plain, strongest, 0.65 * one_colour) / bright;
    return pow(clamp(g, 0.0, 1.0), 0.66);
  }

  float around(vec2 p, float far) {   // the average brightness in a ring
    float sum = 0.0;
    for (int i = 0; i < 8; i++) {
      float turn = 6.2832 * float(i) / 8.0;
      sum += grey(p + vec2(cos(turn), sin(turn)) * far * dot_at);
    }
    return sum / 8.0;
  }

  void main() {
    vec2 p = at * crop + shift;
    if (dots < 0.5) { gl_FragColor = vec4(texture2D(picture, p).rgb, 1.0); return; }
    float here = (grey(p) * 2.0 + around(p, size * 0.22)) / 3.0;
    float near = around(p, size * 1.0);
    float wide = (around(p, size * 5.0) + around(p, size * 10.0)) / 2.0;
    float shade = clamp(here + (here - wide) * 0.4, 0.0, 1.0);

    // Dots in a slanted grid: the darker the picture, the less white shows
    vec2 grid = vec2(gl_FragCoord.x + gl_FragCoord.y, gl_FragCoord.x - gl_FragCoord.y) * 4.4429 / size;
    float screen = (cos(grid.x) + cos(grid.y)) / 4.0 + 0.5;
    float white = 1.0 / (1.0 + exp(-(clamp((shade - 0.16) / 0.56, 0.0, 1.0) - screen * 0.86 - 0.07) * 13.0));

    // Ink lines: places darker than what is right next to them
    float line = 1.0 - smoothstep(0.035, 0.10, near - here);
    gl_FragColor = vec4(mix(ink, vec3(1.0), white * line), 1.0);
  }`;

// The style sheet chooses the ink, such as --drawn-in: #a81564
function inkColour(canvas) {
  const hex = getComputedStyle(canvas).getPropertyValue("--drawn-in").trim() || "#000000";
  return [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255);
}

function makeManga(canvas) {
  const gl = canvas.getContext("webgl", { alpha: false, preserveDrawingBuffer: true });
  if (!gl) return null;
  const program = gl.createProgram();
  for (const [kind, code] of [[gl.VERTEX_SHADER, CORNERS], [gl.FRAGMENT_SHADER, INK]]) {
    const shader = gl.createShader(kind);
    gl.shaderSource(shader, code);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.bindAttribLocation(program, 0, "corner");
  gl.vertexAttribPointer(gl.getAttribLocation(program, "corner"), 2, gl.FLOAT, false, 0, 0);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, gl.CLAMP_TO_EDGE);
  for (const way of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, way, gl.LINEAR);
  const set = (name, ...values) => gl[`uniform${values.length}f`](gl.getUniformLocation(program, name), ...values);

  // focus says which part to keep when the picture is cropped: 0 is left, 1 is right
  return function draw(source, look, { dots = true, focus = 0.5 } = {}) {
    // Sharp screens get up to twice the pixels, but a full 4K screen of them would slow the video down
    const most = Math.sqrt(3e6 / Math.max(1, canvas.clientWidth * canvas.clientHeight));
    const sharp = Math.min(window.devicePixelRatio || 1, 2, Math.max(1, most));
    const width = Math.round(canvas.clientWidth * sharp), height = Math.round(canvas.clientHeight * sharp);
    const wide = source.videoWidth || source.naturalWidth, high = source.videoHeight || source.naturalHeight;
    if (!width || !height || !wide || !high) return;
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    gl.viewport(0, 0, width, height);
    const scale = Math.max(width / wide, height / high);
    const crop = [width / (wide * scale), height / (high * scale)];
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, source);
    set("crop", ...crop);
    set("shift", (1 - crop[0]) * focus, (1 - crop[1]) * 0.35);
    set("dot_at", 1 / (wide * scale), 1 / (high * scale));
    set("size", 4.6 * sharp);
    set("bright", look.bright);
    set("one_colour", look.one_colour);
    set("dots", dots ? 1 : 0);
    set("ink", ...inkColour(canvas));
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
}
