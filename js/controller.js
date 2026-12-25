/* Traffic light algorithm: same rules as Controller.step() in web_server.py */
const ROADS = ['BR','TL','BL','TR'];
const PAIRS = {A:['BR','TL'], B:['BL','TR']};
const OTHER = {A:'B', B:'A'};
const S = {min_green:5, max_green:40, decide_every:1, margin:2, max_wait:120, yellow:3, all_red:2, headway:2, start_lost:2};
class Controller {
  constructor(){
    this.t = 0;
    this.queues = {BR:0,TL:0,BL:0,TR:0};
    this.passed = {BR:0,TL:0,BL:0,TR:0};
    this.timer  = {BR:0,TL:0,BL:0,TR:0};
    this.state = 'ALL_RED'; this.pair = 'A'; this.nextPair = 'A';
    this.start = 0; this.rule = 'START';
    this.since = {A:null, B:null};
    this.lastDecision = 0; this.forced = null; this.planned = 0;
  }
  demand(p){ return PAIRS[p].reduce((n,r)=>n+this.queues[r],0); }
  busiest(p){ return Math.max(...PAIRS[p].map(r=>this.queues[r])); }
  isRed(p){ return !(this.state!=='ALL_RED' && this.pair===p); }
  waited(p){ return this.since[p]===null ? 0 : this.t-this.since[p]; }
  elapsed(){ return this.t-this.start; }
  color(r){ return this.state!=='ALL_RED' && PAIRS[this.pair].includes(r) ? (this.state==='GREEN'?'G':'Y') : 'R'; }
  updateWaiting(){
    for(const p in PAIRS){
      if(this.isRed(p) && this.demand(p)>0){ if(this.since[p]===null) this.since[p]=this.t; }
      else this.since[p]=null;
    }
  }
  go(state, rule){ this.state=state; this.start=this.t; this.rule=rule; }
  step(dt){
    this.t += dt;
    const el = this.elapsed();
    this.updateWaiting();
    if(this.state==='ALL_RED'){
      if(el < S.all_red) return;
      const a=this.demand('A'), b=this.demand('B');
      let nxt;
      if(this.forced && this.demand(this.forced)>0) nxt=this.forced;   // waited 120 s: its turn
      else if(a!==b) nxt = a>b ? 'A' : 'B';                            // more cars wins
      else nxt = this.nextPair;                                        // tie: the other side
      this.forced=null; this.pair=nxt;
      for(const r of ROADS) this.timer[r]=S.headway;
      this.lastDecision=this.t;
      this.planned=Math.min(S.max_green, Math.max(S.min_green, S.start_lost+this.busiest(nxt)*S.headway));
      this.go('GREEN','NEW');
      this.updateWaiting();
    } else if(this.state==='GREEN'){
      if(el >= S.start_lost) for(const r of PAIRS[this.pair]){
        if(this.queues[r]>0){
          this.timer[r]+=dt;
          if(this.timer[r]>=S.headway){ this.queues[r]--; this.passed[r]++; this.timer[r]=0; }
        } else this.timer[r]=S.headway;
      }
      if(this.t-this.lastDecision < S.decide_every) return;
      this.lastDecision=this.t;
      const other=OTHER[this.pair], mine=this.demand(this.pair), theirs=this.demand(other);
      if(theirs===0) this.rule='R1';
      else if(el<S.min_green) this.rule='R2';
      else if(mine===0) this.go('YELLOW','R3');
      else if(this.waited(other)>=S.max_wait){ this.forced=other; this.go('YELLOW','R4'); }
      else if(el<this.planned) this.rule='R5';
      else if(theirs>=mine+S.margin) this.go('YELLOW','R6');
      else this.rule='R7';
    } else if(el>=S.yellow){
      this.nextPair=OTHER[this.pair];
      this.go('ALL_RED','CLEAR');
    }
  }
  setCars(r,n){
    this.queues[r]=Math.max(0,Math.min(30,n));
    if(this.state!=='GREEN') return;                                    // extend green for cars that just arrived
    const el=this.elapsed(), need=Math.min(S.max_green, this.busiest(this.pair)*S.headway);
    if(el+need>this.planned) this.planned=el+need;
  }
}
