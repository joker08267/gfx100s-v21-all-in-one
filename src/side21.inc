/* V2.1 cold start. Only a second-scale, no-eye map with strong adjacent
 * interior support can recover a lateral peak one cell beyond the centre.
 * Use the interior value, never grant the exterior peak's higher score. */
    if (!o->face && radius!=f->h && !valid_pair(f->eye) && !valid_pair(f->eye+2)
        && o->eye>=SCORE && (pk/10==4 || pk/10==5)
        && (pk%10==2 || pk%10==7)) {
        int inside=pk+(pk%10==2?1:-1);
        if (m[2*inside]>=SCORE && m[2*pk]>=SCORE+16){
            o->face=m[2*inside];
            o->calls|=256; /* private tag, stripped before legacy reporting */
        }
    }
