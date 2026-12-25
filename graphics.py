"""OpenGL 3.3 для композиции и оптических эффектов. Без PyOpenGL работает путь Pygame."""
import os
import sys


def prefer_discrete():
    if sys.platform.startswith("linux") and os.getenv("TYPING_RENDERER") != "cpu":
        if os.path.isdir("/proc/driver/nvidia/gpus") and os.path.exists("/dev/nvidia0"):
            os.environ.setdefault("__NV_PRIME_RENDER_OFFLOAD", "1")
            os.environ.setdefault("__GLX_VENDOR_LIBRARY_NAME", "nvidia")
        elif os.path.exists("/dev/dri/card1") and os.path.exists("/dev/dri/card0"):
            os.environ.setdefault("DRI_PRIME", "1")


VERTEX = """#version 330 core
out vec2 uv;
void main(){
    vec2 v = vec2((gl_VertexID<<1)&2, gl_VertexID&2);
    gl_Position=vec4(v*2.-1.,0.,1.);
    uv=vec2(v.x,1.-v.y);
}
"""

# Горизонтальная свёртка обоих экранов в RG16F, затем вертикальная в координатах
# повёрнутой плоскости. Билинейная выборка объединяет две соседние точки ядра.
FRAGMENT = """#version 330 core
in vec2 uv;
out vec4 frag;
uniform sampler2D sky, page, prior, letters, temp, front;
uniform vec2 screen, corner, size;
uniform mat3 inverseView;
uniform float blendTime;
uniform bool horizontal, hasOverlay, hasFront;
uniform vec2 taps[64];
uniform ivec2 counts;
float convolve(sampler2D tex, vec2 q, vec2 stepUV, int id, int channel){
    int base=id*32;
    float value=texture(tex,q)[channel]*taps[base].y;
    for(int i=1;i<counts[id];++i){
        vec2 tap=taps[base+i];
        vec2 offset=stepUV*tap.x;
        value+=tap.y*(texture(tex,q+offset)[channel]+texture(tex,q-offset)[channel]);
    }
    return value;
}
void main(){
    if(horizontal){
        vec2 q=vec2(uv.x,1.-uv.y);
        vec2 stepUV=vec2(1./size.x,0.);
        frag=vec4(convolve(prior,q,stepUV,0,0),convolve(page,q,stepUV,1,0),0.,1.);
        return;
    }
    vec3 pos=inverseView*vec3((uv*screen-corner)/size,1.);
    vec2 q=pos.xy/pos.z;
    vec3 color=texture(sky,uv).rgb;
    if(all(greaterThanEqual(q,vec2(0.))) && all(lessThanEqual(q,vec2(1.)))){
        if(blendTime<1.){
            vec2 stepUV=vec2(0.,1./size.y);
            float a=convolve(temp,q,stepUV,0,0);
            float b=convolve(temp,q,stepUV,1,1);
            color+=mix(a,b,blendTime);
        }else{
            color+=texture(page,q).rgb;
        }
        if(hasOverlay) color+=texture(letters,q).rgb;
    }
    if(hasFront) color+=texture(front,uv).rgb;
    frag=vec4(color,1.);
}
"""


def kernel(sigma):
    import math
    if sigma < .01:
        return [(0.,1.)]
    count = min(31,math.ceil(1.6*sigma))
    weights = [math.exp(-.5*(i/sigma)**2) for i in range(2*count+1)]
    norm = 2*sum(weights)-1
    result = [(0.,1/norm)]
    for i in range(1,len(weights),2):
        weight = weights[i]+weights[i+1]
        if weight:
            result.append((i+weights[i+1]/weight,weight/norm))
    return result


class Compositor:
    def __init__(self, size):
        from OpenGL import GL as gl
        from OpenGL.GL.shaders import compileProgram, compileShader
        self.gl = gl
        self.name = gl.glGetString(gl.GL_RENDERER).decode(errors="replace")
        if "llvmpipe" in self.name.lower() and os.getenv("TYPING_RENDERER") != "gl":
            raise RuntimeError("Доступен только программный OpenGL")
        self.vao = gl.glGenVertexArrays(1)
        gl.glBindVertexArray(self.vao)
        self.program = compileProgram(compileShader(VERTEX,gl.GL_VERTEX_SHADER),
                                      compileShader(FRAGMENT,gl.GL_FRAGMENT_SHADER),validate=False)
        gl.glUseProgram(self.program)
        names = "sky page prior letters temp front screen corner size inverseView blendTime horizontal hasOverlay hasFront counts taps"
        self.uniforms = {name: gl.glGetUniformLocation(self.program,name) for name in names.split()}
        self.size = size
        gl.glUniform2f(self.uniforms["screen"],*size)
        self.textures = gl.glGenTextures(6)
        self.sizes = [None]*6
        self.fbo = gl.glGenFramebuffers(1)
        self.old = None
        for i, name in enumerate(("sky","page","prior","letters","temp","front")):
            gl.glUniform1i(self.uniforms[name],i)
            gl.glActiveTexture(gl.GL_TEXTURE0+i)
            gl.glBindTexture(gl.GL_TEXTURE_2D,int(self.textures[i]))
            for coord in (gl.GL_TEXTURE_WRAP_S,gl.GL_TEXTURE_WRAP_T):
                gl.glTexParameteri(gl.GL_TEXTURE_2D,coord,gl.GL_CLAMP_TO_EDGE)
            for f in (gl.GL_TEXTURE_MAG_FILTER, gl.GL_TEXTURE_MIN_FILTER):
                gl.glTexParameteri(gl.GL_TEXTURE_2D,f,gl.GL_LINEAR)

    def upload(self, unit, layer):
        gl = self.gl
        gl.glActiveTexture(gl.GL_TEXTURE0+unit)
        target = gl.GL_TEXTURE_2D
        if self.sizes[unit] != layer.get_size():
            self.sizes[unit] = layer.get_size()
            gl.glTexImage2D(target,0,gl.GL_RGBA8,*layer.get_size(),0,gl.GL_BGRA,gl.GL_UNSIGNED_BYTE,None)
        from ctypes import c_void_p
        gl.glTexSubImage2D(target,0,0,0,*layer.get_size(),gl.GL_BGRA,gl.GL_UNSIGNED_BYTE,c_void_p(layer._pixels_address))

    def horizontal(self, size, amount):
        import numpy as np
        gl, u = self.gl, self.uniforms
        radius = 4.5*size[0]/800
        taps = np.zeros((64,2),dtype=np.float32)
        a,b = kernel(radius*amount), kernel(radius*(1-amount))
        taps[:len(a)] = a
        taps[32:32+len(b)] = b
        gl.glUniform2fv(u["taps"],64,taps)
        gl.glUniform2i(u["counts"],len(a),len(b))
        gl.glActiveTexture(gl.GL_TEXTURE4)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER,self.fbo)
        if self.sizes[4] != size:
            gl.glTexImage2D(gl.GL_TEXTURE_2D,0,gl.GL_RG16F,*size,0,gl.GL_RG,gl.GL_FLOAT,None)
            gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0, gl.GL_TEXTURE_2D,int(self.textures[4]),0)
            if gl.glCheckFramebufferStatus(gl.GL_FRAMEBUFFER) != gl.GL_FRAMEBUFFER_COMPLETE:
                raise RuntimeError("Недоступен буфер размытия RG16F")
            self.sizes[4] = size
        gl.glBindTexture(gl.GL_TEXTURE_2D,0)
        gl.glViewport(0,0,*size)
        gl.glUniform1i(u["horizontal"],1)
        gl.glDrawArrays(gl.GL_TRIANGLES,0,3)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER,0)
        gl.glBindTexture(gl.GL_TEXTURE_2D,int(self.textures[4]))

    def present(self, background, page, rect, menu, view, overlay, front=None):
        gl, u = self.gl, self.uniforms
        self.upload(0,background)
        self.upload(1,page)
        if overlay is not None:
            self.upload(3,overlay)
        if front is not None:
            self.upload(5,front)
        gl.glUniform1i(u["hasOverlay"],int(overlay is not None))
        gl.glUniform1i(u["hasFront"],int(front is not None))
        gl.glUniform2f(u["corner"],*rect.topleft)
        gl.glUniform2f(u["size"],*rect.size)
        gl.glUniformMatrix3fv(u["inverseView"],1,gl.GL_TRUE,view.inverse.astype("float32"))
        gl.glUniform1f(u["blendTime"],menu.blend)
        if menu.previous is not None:
            if menu.previous is not self.old:
                self.upload(2,menu.previous)
            self.horizontal(rect.size,menu.blend)
        self.old = menu.previous
        gl.glViewport(0,0,*self.size)
        gl.glUniform1i(u["horizontal"],0)
        gl.glDrawArrays(gl.GL_TRIANGLES,0,3)

    def close(self):
        self.gl.glDeleteTextures(self.textures)
        self.gl.glDeleteFramebuffers(1,[self.fbo])
        self.gl.glDeleteVertexArrays(1,[self.vao])
        self.gl.glDeleteProgram(self.program)
