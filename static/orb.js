(() => {
    const canvas = document.getElementById("orb-canvas");
    const orbit = canvas?.closest(".welcome-orbit");
    const welcome = canvas?.closest(".welcome");
    if (!canvas || !orbit || !welcome) return;

    const gl = canvas.getContext("webgl2", {
        alpha: true,
        antialias: true,
        premultipliedAlpha: true,
        powerPreference: "low-power",
    });
    if (!gl) return;

    const vertexSource = `#version 300 es
        in vec2 a_position;
        void main() {
            gl_Position = vec4(a_position, 0.0, 1.0);
        }
    `;
    const fragmentSource = `#version 300 es
        precision highp float;
        uniform vec2 u_resolution;
        uniform float u_time;
        out vec4 out_color;

        float hash(vec3 p) {
            p = fract(p * 0.3183099 + 0.1);
            p *= 17.0;
            return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
        }

        float noise3(vec3 p) {
            vec3 cell = floor(p);
            vec3 local = fract(p);
            local = local * local * (3.0 - 2.0 * local);
            float a = mix(hash(cell), hash(cell + vec3(1.0, 0.0, 0.0)), local.x);
            float b = mix(hash(cell + vec3(0.0, 1.0, 0.0)), hash(cell + vec3(1.0, 1.0, 0.0)), local.x);
            float c = mix(hash(cell + vec3(0.0, 0.0, 1.0)), hash(cell + vec3(1.0, 0.0, 1.0)), local.x);
            float d = mix(hash(cell + vec3(0.0, 1.0, 1.0)), hash(cell + vec3(1.0, 1.0, 1.0)), local.x);
            return mix(mix(a, b, local.y), mix(c, d, local.y), local.z);
        }

        float fbm(vec3 p) {
            float value = 0.0;
            float amplitude = 0.5;
            for (int octave = 0; octave < 4; octave++) {
                value += amplitude * noise3(p);
                p = p * 2.03 + vec3(13.1, 7.7, 5.3);
                amplitude *= 0.5;
            }
            return value;
        }

        void main() {
            vec2 screen = (gl_FragCoord.xy / u_resolution) * 2.0 - 1.0;
            screen.x *= u_resolution.x / u_resolution.y;
            vec3 ray_origin = vec3(0.0, 0.0, 2.65);
            vec3 ray_direction = normalize(vec3(screen, -1.8));
            float radius = 0.79;
            float projection = dot(ray_origin, ray_direction);
            float intersection = projection * projection - (dot(ray_origin, ray_origin) - radius * radius);

            if (intersection < 0.0) {
                float distance_to_center = length(screen);
                float halo = exp(-max(distance_to_center - 0.66, 0.0) * 10.0)
                    * smoothstep(1.18, 0.66, distance_to_center) * 0.2;
                out_color = vec4(vec3(0.34, 0.19, 0.88) * halo, halo);
                return;
            }

            float distance_on_ray = -projection - sqrt(intersection);
            vec3 position = ray_origin + ray_direction * distance_on_ray;
            vec3 normal = normalize(position);
            float rotation = u_time * 0.17;
            float sine = sin(rotation);
            float cosine = cos(rotation);
            vec3 surface = vec3(
                cosine * position.x - sine * position.z,
                position.y,
                sine * position.x + cosine * position.z
            ) / radius;

            float drift = u_time * 0.12;
            float cloud = fbm(surface * 3.2 + vec3(drift, -drift * 0.55, 0.0));
            float detail = fbm(surface * 5.8 + vec3(0.0, drift, -drift * 0.7));
            float current = sin((surface.x * 2.0 + surface.y * 3.4 + surface.z + cloud * 2.4) * 15.0 + u_time * 0.38);
            float filament = pow(1.0 - abs(current), 6.0) * smoothstep(0.24, 0.68, detail);

            vec3 deep_violet = vec3(0.045, 0.025, 0.18);
            vec3 royal_blue = vec3(0.24, 0.15, 0.72);
            vec3 albedo = mix(deep_violet, royal_blue, smoothstep(0.22, 0.78, cloud));
            albedo = mix(albedo, vec3(0.19, 0.62, 0.95), filament * 0.72);
            albedo += vec3(0.18, 0.08, 0.38) * pow(detail, 3.0);

            vec3 light_direction = normalize(vec3(-0.48, 0.69, 0.8));
            vec3 view_direction = normalize(-ray_direction);
            float diffuse = max(dot(normal, light_direction), 0.0);
            float fresnel = pow(1.0 - max(dot(normal, view_direction), 0.0), 3.2);
            float specular = pow(max(dot(reflect(-light_direction, normal), view_direction), 0.0), 52.0);
            float broad_gloss = pow(max(dot(reflect(-light_direction, normal), view_direction), 0.0), 8.0);
            vec3 color = albedo * (0.3 + diffuse * 0.9);
            color += vec3(0.78, 0.79, 1.0) * specular * 1.35;
            color += vec3(0.42, 0.24, 1.0) * broad_gloss * 0.2;
            color += vec3(0.38, 0.52, 1.0) * fresnel * 0.9;
            color += vec3(0.38, 0.82, 1.0) * filament * 0.32;
            out_color = vec4(color, 1.0);
        }
    `;

    function compileShader(type, source) {
        const shader = gl.createShader(type);
        if (!shader) {
            console.error("Dishanth AI orb could not create a WebGL shader.");
            return null;
        }
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
            console.error("Dishanth AI orb shader compilation failed:", gl.getShaderInfoLog(shader));
            gl.deleteShader(shader);
            return null;
        }
        return shader;
    }

    const vertexShader = compileShader(gl.VERTEX_SHADER, vertexSource);
    const fragmentShader = compileShader(gl.FRAGMENT_SHADER, fragmentSource);
    if (!vertexShader || !fragmentShader) return;

    const program = gl.createProgram();
    if (!program) {
        console.error("Dishanth AI orb could not create a WebGL program.");
        return;
    }
    gl.attachShader(program, vertexShader);
    gl.attachShader(program, fragmentShader);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
        console.error("Dishanth AI orb program linking failed:", gl.getProgramInfoLog(program));
        return;
    }

    const positionLocation = gl.getAttribLocation(program, "a_position");
    const resolutionLocation = gl.getUniformLocation(program, "u_resolution");
    const timeLocation = gl.getUniformLocation(program, "u_time");
    const buffer = gl.createBuffer();
    if (positionLocation < 0 || !resolutionLocation || !timeLocation || !buffer) {
        console.error("Dishanth AI orb could not initialize its WebGL geometry.");
        return;
    }

    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(
        gl.ARRAY_BUFFER,
        new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]),
        gl.STATIC_DRAW,
    );
    gl.enableVertexAttribArray(positionLocation);
    gl.vertexAttribPointer(positionLocation, 2, gl.FLOAT, false, 0, 0);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    orbit.classList.add("has-webgl");

    function resize() {
        const bounds = canvas.getBoundingClientRect();
        const pixelRatio = Math.min(window.devicePixelRatio || 1, 1.5);
        canvas.width = Math.max(1, Math.round(bounds.width * pixelRatio));
        canvas.height = Math.max(1, Math.round(bounds.height * pixelRatio));
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.uniform2f(resolutionLocation, canvas.width, canvas.height);
    }

    function draw(time) {
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniform1f(timeLocation, time);
        gl.drawArrays(gl.TRIANGLES, 0, 6);
    }

    const motionPreference = window.matchMedia("(prefers-reduced-motion: reduce)");
    let animationFrame = 0;

    function animate() {
        animationFrame = 0;
        if (document.hidden || welcome.hidden || motionPreference.matches) return;
        draw(performance.now() * 0.001);
        animationFrame = window.requestAnimationFrame(animate);
    }

    function resumeAnimation() {
        if (!animationFrame && !document.hidden && !welcome.hidden && !motionPreference.matches) {
            animationFrame = window.requestAnimationFrame(animate);
        }
    }

    resize();
    draw(0);
    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", resumeAnimation);
    motionPreference.addEventListener("change", () => {
        if (motionPreference.matches) {
            window.cancelAnimationFrame(animationFrame);
            animationFrame = 0;
            draw(0);
        } else {
            resumeAnimation();
        }
    });
    new MutationObserver(resumeAnimation).observe(welcome, {
        attributes: true,
        attributeFilter: ["hidden"],
    });
    resumeAnimation();
})();
