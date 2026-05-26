"""
법령판례검색 MCP 서버

한국 법원 판례를 law.go.kr 공식 Open API를 통해 검색하는 MCP 서버입니다.
"""

import os
import httpx
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()
mcp = FastMCP("법령판례검색")

OC = os.environ.get("LAW_API_OC", "contact")
SEARCH_URL = "http://www.law.go.kr/DRF/lawSearch.do"
DETAIL_URL = "http://www.law.go.kr/DRF/lawService.do"


@mcp.tool()
async def search_precedents(
    query: str,
    max_results: int = 20,
    page: int = 1,
    sort: str = "",
    org: str = "",
    date_range: str = "",
) -> str:
    """
    한국 법원 판례 목록을 키워드로 검색합니다.

    law.go.kr 공식 Open API를 통해 판례를 검색하고 기본 정보 목록을 반환합니다.
    검색 결과에는 사건명, 법원 및 선고 정보, 판례일련번호(precSeq)가 포함됩니다.
    판례일련번호를 사용하여 get_precedent_detail()로 상세 내용을 조회할 수 있습니다.

    Parameters:
        query: 검색 키워드 (예: "손해배상", "계약해제", "부당해고")
        max_results: 최대 결과 수 (기본값: 20, 최대 100)
        page: 페이지 번호 (기본값: 1)
        sort: 정렬 기준 (예: "date" 선고일자순, 기본값: 관련도순)
        org: 법원종류코드 (예: "400201" 대법원, 빈 문자열이면 전체)
        date_range: 선고일자 범위 (형식: YYYYMMDD~YYYYMMDD, 예: "20200101~20231231")

    Returns:
        검색된 판례 목록 (사건명, 법원/선고 정보, 판례일련번호 포함)
        판례일련번호로 get_precedent_detail(precedent_id)를 호출하면 상세 내용을 조회할 수 있습니다.
    """
    params: dict = {
        "OC": OC,
        "target": "prec",
        "type": "JSON",
        "query": query,
        "display": str(min(max_results, 100)),
        "page": str(page),
    }
    if sort:
        params["sort"] = sort
    if org:
        params["org"] = org
    if date_range:
        params["prec_yd"] = date_range

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(SEARCH_URL, params=params)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        return "오류: 요청 시간이 초과되었습니다. 잠시 후 다시 시도해주세요."
    except httpx.HTTPStatusError as e:
        return f"오류: HTTP 오류가 발생했습니다. 상태 코드: {e.response.status_code}"
    except httpx.RequestError as e:
        return f"오류: 네트워크 오류가 발생했습니다. {str(e)}"
    except Exception as e:
        return f"오류: 예상치 못한 오류가 발생했습니다. {str(e)}"

    try:
        # API 레벨 에러 응답 처리
        if "result" in data and "msg" in data:
            return f"오류: {data['result']}\n{data['msg']}"

        search_result = data.get("PrecSearch", {})
        total_cnt = search_result.get("totalCnt", 0)
        items = search_result.get("prec", [])

        # API가 단일 결과를 dict로 반환하는 경우 처리
        if isinstance(items, dict):
            items = [items]

        if not items:
            return f"검색 결과가 없습니다.\n검색어: {query}"

        lines = [
            f"판례 검색 결과 (검색어: \"{query}\", {page}페이지, 총 {total_cnt}건)",
            "=" * 60,
        ]

        for i, item in enumerate(items, start=1):
            prec_seq = item.get("판례일련번호", "")
            case_name = item.get("사건명", "")
            case_no = item.get("사건번호", "")
            date = item.get("선고일자", "")
            court = item.get("법원명", "")
            case_type = item.get("사건종류명", "")
            judgment_type = item.get("판결유형", "")
            sentence = item.get("선고", "")

            # 선고일자 포맷: YYYYMMDD → YYYY. MM. DD.
            if date and len(date) == 8:
                date_fmt = f"{date[:4]}. {date[4:6]}. {date[6:]}."
            else:
                date_fmt = date

            lines.append(f"\n{i}. {case_name}")
            court_line_parts = []
            if court:
                court_line_parts.append(court)
            if date_fmt:
                court_line_parts.append(date_fmt)
            if sentence:
                court_line_parts.append(sentence)
            if case_no:
                court_line_parts.append(case_no)
            if judgment_type:
                court_line_parts.append(judgment_type)
            if court_line_parts:
                lines.append(f"   [{' '.join(court_line_parts)}]")
            if case_type:
                lines.append(f"   사건종류: {case_type}")
            if prec_seq:
                lines.append(f"   판례일련번호: {prec_seq}")
                lines.append(f"   [상세 조회: get_precedent_detail('{prec_seq}')]")

        lines.append("\n" + "=" * 60)
        if len(items) == int(params["display"]):
            lines.append(f"다음 페이지: search_precedents(query=\"{query}\", page={page + 1})")

        return "\n".join(lines)

    except Exception as e:
        return f"오류: 응답 파싱 중 오류가 발생했습니다. {str(e)}"


@mcp.tool()
async def get_precedent_detail(
    precedent_id: str,
) -> str:
    """
    판례일련번호(precSeq)로 특정 판례의 상세 내용을 조회합니다.

    law.go.kr 공식 Open API를 통해 판례 상세 정보를 반환합니다.
    판례일련번호는 search_precedents() 검색 결과에서 확인할 수 있습니다.

    반환 정보:
    - 사건명, 사건번호, 선고일자, 법원 정보
    - 판시사항: 법원이 판단한 주요 법률 쟁점
    - 판결요지: 판결의 핵심 내용 요약 (없을 수 있음)
    - 참조조문: 관련 법령 조문
    - 참조판례: 관련 선례 판례
    - 판례내용: 판결문 전문

    Parameters:
        precedent_id: 판례일련번호 (예: "225429"). search_precedents()로 조회한 번호를 사용합니다.

    Returns:
        판례의 상세 정보 (판시사항, 판결요지, 판례내용 등 가용한 모든 섹션 포함)
    """
    if not precedent_id or not precedent_id.strip():
        return "오류: 판례일련번호를 입력해주세요."

    params = {
        "OC": OC,
        "target": "prec",
        "type": "JSON",
        "ID": precedent_id.strip(),
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(DETAIL_URL, params=params)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        return "오류: 요청 시간이 초과되었습니다. 잠시 후 다시 시도해주세요."
    except httpx.HTTPStatusError as e:
        return f"오류: HTTP 오류가 발생했습니다. 상태 코드: {e.response.status_code}"
    except httpx.RequestError as e:
        return f"오류: 네트워크 오류가 발생했습니다. {str(e)}"
    except Exception as e:
        return f"오류: 예상치 못한 오류가 발생했습니다. {str(e)}"

    try:
        # API 레벨 에러 응답 처리
        if "result" in data and "msg" in data:
            return f"오류: {data['result']}\n{data['msg']}"

        # 상세 API는 PrecService wrapper로 감싸지는 경우와 flat dict인 경우 모두 대응
        item = data.get("PrecService", data) if isinstance(data, dict) else data

        case_name = item.get("사건명", "")
        case_no = item.get("사건번호", "")
        date = item.get("선고일자", "")
        court = item.get("법원명", "")
        pan_si = item.get("판시사항", "")
        pan_gyeol = item.get("판결요지", "")
        ref_jo = item.get("참조조문", "")
        ref_prec = item.get("참조판례", "")
        content = item.get("판례내용", "")

        # 선고일자 포맷: YYYYMMDD → YYYY. MM. DD.
        if date and len(date) == 8:
            date_fmt = f"{date[:4]}. {date[4:6]}. {date[6:]}."
        else:
            date_fmt = date

        lines = [
            "=" * 60,
            "판례 상세 정보",
            "=" * 60,
        ]

        if case_name:
            lines.append(f"사건명:   {case_name}")
        if case_no:
            lines.append(f"사건번호: {case_no}")
        if date_fmt:
            lines.append(f"선고일자: {date_fmt}")
        if court:
            lines.append(f"법원명:   {court}")
        lines.append("")

        if pan_si:
            lines.append("[판시사항]")
            lines.append(pan_si)
            lines.append("")

        if pan_gyeol:
            lines.append("[판결요지]")
            lines.append(pan_gyeol)
            lines.append("")

        if ref_jo:
            lines.append("[참조조문]")
            lines.append(ref_jo)
            lines.append("")

        if ref_prec:
            lines.append("[참조판례]")
            lines.append(ref_prec)
            lines.append("")

        if content:
            lines.append("[판례내용]")
            lines.append(content)
            lines.append("")

        lines.append("=" * 60)

        return "\n".join(lines)

    except Exception as e:
        return f"오류: 응답 파싱 중 오류가 발생했습니다. {str(e)}"


if __name__ == "__main__":
    mcp.run()
