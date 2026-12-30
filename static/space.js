(() => {
    const canvas = document.getElementById("space-canvas");
    const context = canvas?.getContext("2d", { alpha: true });
    if (!canvas || !context) return;

    const motionPreference = window.matchMedia("(prefers-reduced-motion: reduce)");
    let width = 0;
    let height = 0;
    let stars = [];
    let galaxyStars = [];
    let frameId = 0;
    let nextShootingStar = 0;
    let shootingStar = null;
    let pointerX = 0;
    let pointerY = 0;
    let targetX = 0;
    let targetY = 0;

    function resize() {
        const pixelRatio = Math.min(window.devicePixelRatio || 1, 1.5);
        width = window.innerWidth;
        height = window.innerHeight;
        canvas.width = Math.max(1, Math.round(width * pixelRatio));
        canvas.height = Math.max(1, Math.round(height * pixelRatio));
        context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);

        const starCount = Math.min(190, Math.max(85, Math.round((width * height) / 7200)));
        stars = Array.from({ length: starCount }, () => ({
            x: Math.random(),
            y: Math.random(),
            radius: Math.random() < 0.08 ? 1.45 : 0.3 + Math.random() * 0.75,
            phase: Math.random() * Math.PI * 2,
            speed: 0.35 + Math.random() * 1.25,
            depth: 0.25 + Math.random() * 0.75,
            hue: Math.random() < 0.45 ? 215 : 265,
        }));
        const galaxyStarCount = Math.min(700, Math.max(260, Math.round((width * height) / 2400)));
        galaxyStars = Array.from({ length: galaxyStarCount }, () => ({
            x: Math.random(),
            offset: (Math.random() + Math.random() + Math.random() - 1.5) * 0.12,
            radius: Math.random() < 0.025 ? 1.1 : 0.12 + Math.random() * 0.55,
            phase: Math.random() * Math.PI * 2,
            speed: 0.2 + Math.random() * 0.7,
            depth: 0.2 + Math.random() * 0.8,
            opacity: 0.18 + Math.random() * 0.42,
            hue: [198, 218, 246, 270][Math.floor(Math.random() * 4)],
        }));
        drawFrame(performance.now());
    }

    function drawNebula(time) {
        const clouds = [
            { x: 0.76, y: 0.22, radius: 0.42, hue: 264, phase: 0.3 },
            { x: 0.18, y: 0.76, radius: 0.38, hue: 218, phase: 2.1 },
            { x: 0.52, y: 0.48, radius: 0.3, hue: 285, phase: 4.2 },
        ];

        context.save();
        context.globalCompositeOperation = "screen";
        clouds.forEach((cloud) => {
            const drift = Math.sin(time * 0.000055 + cloud.phase) * 12;
            const x = width * cloud.x + drift + pointerX * 0.35;
            const y = height * cloud.y + Math.cos(time * 0.000045 + cloud.phase) * 9 + pointerY * 0.35;
            const radius = Math.max(width, height) * cloud.radius;
            const pulse = 0.72 + 0.28 * Math.sin(time * 0.00016 + cloud.phase);
            const glow = context.createRadialGradient(x, y, 0, x, y, radius);
            glow.addColorStop(0, `hsla(${cloud.hue}, 84%, 62%, ${0.12 * pulse})`);
            glow.addColorStop(0.38, `hsla(${cloud.hue}, 78%, 46%, ${0.065 * pulse})`);
            glow.addColorStop(1, `hsla(${cloud.hue}, 76%, 38%, 0)`);
            context.fillStyle = glow;
            context.beginPath();
            context.ellipse(x, y, radius, radius * 0.57, cloud.phase, 0, Math.PI * 2);
            context.fill();
        });
        context.restore();
    }

    function drawMilkyWay(time) {
        context.save();
        context.globalCompositeOperation = "screen";
        context.translate(
            width * 0.52 + Math.sin(time * 0.000035) * 8 + pointerX * 0.2,
            height * 0.52 + Math.cos(time * 0.00004) * 6 + pointerY * 0.2,
        );
        context.rotate(-0.34);
        context.scale(1, 0.24);

        const radius = Math.max(width, height) * 0.92;
        const galacticGlow = context.createRadialGradient(0, 0, radius * 0.04, 0, 0, radius);
        galacticGlow.addColorStop(0, "rgba(159, 164, 255, .12)");
        galacticGlow.addColorStop(0.24, "rgba(113, 137, 255, .08)");
        galacticGlow.addColorStop(0.68, "rgba(81, 92, 196, .035)");
        galacticGlow.addColorStop(1, "rgba(54, 63, 138, 0)");
        context.fillStyle = galacticGlow;
        context.beginPath();
        context.ellipse(0, 0, radius, radius * 0.8, 0, 0, Math.PI * 2);
        context.fill();
        context.restore();

        const seconds = time * 0.001;
        galaxyStars.forEach((star) => {
            const x = (star.x * width + seconds * star.depth * 0.7 + width) % width;
            const centerLine = 0.76 - star.x * 0.49 + Math.sin(star.x * Math.PI * 2) * 0.035;
            const y = (centerLine + star.offset) * height + pointerY * star.depth * 0.35;
            if (y < 0 || y > height) return;

            const dustLane = Math.exp(-Math.pow(star.offset / 0.018, 2));
            const twinkle = 0.58 + 0.42 * Math.sin(seconds * star.speed + star.phase);
            context.globalAlpha = star.opacity * twinkle * (1 - dustLane * 0.62);
            context.fillStyle = `hsl(${star.hue}, 88%, ${star.radius > 0.8 ? 91 : 82}%)`;
            context.beginPath();
            context.arc(x, y, star.radius, 0, Math.PI * 2);
            context.fill();
        });
        context.globalAlpha = 1;
    }

    function drawStars(time) {
        const seconds = time * 0.001;
        stars.forEach((star) => {
            const drift = Math.sin(seconds * 0.07 + star.phase) * 2;
            const x = (star.x * width + drift + pointerX * star.depth + width) % width;
            const y = (star.y * height + Math.cos(seconds * 0.05 + star.phase) * 1.5 + pointerY * star.depth + height) % height;
            const twinkle = 0.22 + (0.5 + 0.5 * Math.sin(seconds * star.speed + star.phase)) * 0.6;
            context.globalAlpha = twinkle;
            context.fillStyle = `hsl(${star.hue}, 88%, ${star.radius > 1 ? 90 : 78}%)`;
            context.beginPath();
            context.arc(x, y, star.radius, 0, Math.PI * 2);
            context.fill();
            if (star.radius > 1) {
                context.globalAlpha = twinkle * 0.5;
                context.shadowColor = `hsl(${star.hue}, 100%, 78%)`;
                context.shadowBlur = 9;
                context.fill();
                context.shadowBlur = 0;
            }
        });
        context.globalAlpha = 1;
    }

    function drawShootingStar(time) {
        if (!shootingStar && time >= nextShootingStar) {
            shootingStar = {
                x: width * (0.16 + Math.random() * 0.7),
                y: height * (0.08 + Math.random() * 0.48),
                started: time,
                duration: 1050,
            };
            nextShootingStar = time + 7000 + Math.random() * 9000;
        }
        if (!shootingStar) return;

        const progress = (time - shootingStar.started) / shootingStar.duration;
        if (progress >= 1) {
            shootingStar = null;
            return;
        }

        const headX = shootingStar.x + progress * 170;
        const headY = shootingStar.y + progress * 84;
        const tail = context.createLinearGradient(headX, headY, headX - 112, headY - 56);
        tail.addColorStop(0, "rgba(255, 255, 255, .95)");
        tail.addColorStop(0.18, "rgba(174, 204, 255, .64)");
        tail.addColorStop(1, "rgba(142, 132, 255, 0)");
        context.save();
        context.globalAlpha = Math.sin(progress * Math.PI) * 0.8;
        context.strokeStyle = tail;
        context.lineWidth = 1.2;
        context.shadowColor = "rgba(171, 191, 255, .9)";
        context.shadowBlur = 9;
        context.beginPath();
        context.moveTo(headX, headY);
        context.lineTo(headX - 112, headY - 56);
        context.stroke();
        context.fillStyle = "rgba(255, 255, 255, .95)";
        context.beginPath();
        context.arc(headX, headY, 1.5, 0, Math.PI * 2);
        context.fill();
        context.restore();
    }

    function drawFrame(time) {
        context.clearRect(0, 0, width, height);
        drawNebula(time);
        drawMilkyWay(time);
        drawStars(time);
        if (!motionPreference.matches) drawShootingStar(time);
    }

    function animate(time) {
        frameId = 0;
        if (document.hidden || motionPreference.matches) return;
        pointerX += (targetX - pointerX) * 0.025;
        pointerY += (targetY - pointerY) * 0.025;
        drawFrame(time);
        frameId = window.requestAnimationFrame(animate);
    }

    function resumeAnimation() {
        if (!frameId && !document.hidden && !motionPreference.matches) {
            frameId = window.requestAnimationFrame(animate);
        }
    }

    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", (event) => {
        targetX = (event.clientX / Math.max(width, 1) - 0.5) * 9;
        targetY = (event.clientY / Math.max(height, 1) - 0.5) * 9;
    }, { passive: true });
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
            window.cancelAnimationFrame(frameId);
            frameId = 0;
        } else {
            resumeAnimation();
        }
    });
    motionPreference.addEventListener("change", () => {
        if (motionPreference.matches) {
            window.cancelAnimationFrame(frameId);
            frameId = 0;
            drawFrame(0);
        } else {
            resumeAnimation();
        }
    });

    resize();
    resumeAnimation();
})();
