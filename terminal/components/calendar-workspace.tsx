import { Empty, SectionTitle } from "./macro-workspace";

export function CalendarWorkspace(){return <div className="workspace">
 <header className="page-heading"><div><span className="eyebrow">이벤트 캘린더 · 계약 셸</span><h1>이벤트 캘린더</h1><p>공식 검증 일정만 연결하며 합의치는 승인된 공급자가 제공할 때만 표시합니다.</p></div><span className="status">Part 5B-2 통합 예정</span></header>
 <div className="view-tabs"><button>월간</button><button>주간</button><button className="active">리스트</button></div>
 <section className="panel calendar-shell" data-testid="calendar-shell"><SectionTitle title="예정 이벤트" meta="일정 공급자 미연결"/><Empty text="검증된 일정이 연결되기 전에는 미래 이벤트를 생성하지 않습니다."/>
 <div className="event-contract"><span>이전값</span><span>합의치</span><span>실제값</span><span>수정값</span><span>서프라이즈</span><span>영향 자산</span><span>차트 마커</span></div></section>
 </div>}
