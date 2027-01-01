// Draw new characters here, then run:  node draw.js   and look with:  python3 preview.py
// Rules are in ../MAKE_NEW_ASSETS.md. The object stands on y=0, x=0 is its middle, up is negative.
// TT runs 0 to 2 and must loop, so only use sin(TT*PI), sin(TT*PI*2), sin(TT*PI*4)...
//
// Example: a syringe
const syringe=()=>{sh(0,8,90);at(0,-20,1,.06*sin(TT*PI),()=>{
   rr(-44,-250,88,190,18,'#EAF7FF');rr(-44,-170,88,110,14,C.cy);
   rr(-70,-268,140,24,10,C.st2);rr(-10,-330,20,66,6,C.st2);rr(-54,-344,108,20,10,C.st2);
   ln([[0,-60],[0,-6]],C.st2,9);face(0,-120,1,'happy')})};
const ADD={syringe:[()=>syringe(),-110,-365,220,390]};

