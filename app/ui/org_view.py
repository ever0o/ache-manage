# -*- coding: utf-8 -*-
"""组织管理视图（D2）：公司信息 / 团队 / 成员账号 / 角色权限 四页签，页签按权限点显隐。

成员账号页签原地复用 team_view.py 的 TeamView；角色权限页签为 2.0.3 新增
（D14 分区：团队角色区 + 平台角色区，平台角色区仅平台管理员可见），
不移动文件、不改既有 import 链路（附录 A 承诺 5）。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QTextEdit, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import auth, database, permissions, repository, services
from ..models import Team
from .role_dialog import PlatformRolePanel
from .team_view import TeamView


class CompanyInfoTab(QWidget):
    """公司信息页签（org.company.view / .edit）：名称改动后即时刷新标题（R5）。"""

    saved = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        tip = QLabel("公司名称将显示在主窗口、托盘与登录窗口等界面标题处，保存后立即生效。")
        tip.setObjectName("cardMeta")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        form = QFormLayout()
        self._name_edit = QLineEdit()
        self._name_edit.setMaxLength(200)
        self._desc_edit = QTextEdit()
        self._desc_edit.setFixedHeight(90)
        self._desc_edit.setPlaceholderText("可选：公司简介")
        form.addRow("公司名称", self._name_edit)
        form.addRow("公司简介", self._desc_edit)
        layout.addLayout(form)

        row = QHBoxLayout()
        row.addStretch(1)
        self._save_btn = QPushButton("保存")
        self._save_btn.setObjectName("primaryButton")
        self._save_btn.clicked.connect(self._save)
        row.addWidget(self._save_btn)
        layout.addLayout(row)
        layout.addStretch(1)

    def refresh(self) -> None:
        editable = auth.context().has("org.company.edit")
        company = repository.get_company()
        self._name_edit.setText(company.name if company else "")
        self._desc_edit.setPlainText(company.description if company else "")
        self._name_edit.setReadOnly(not editable)
        self._desc_edit.setReadOnly(not editable)
        self._save_btn.setEnabled(editable)
        self._save_btn.setText("保存" if editable else "无编辑权限")

    def _save(self) -> None:
        try:
            services.update_company(
                self._name_edit.text(), self._desc_edit.toPlainText().strip())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        QMessageBox.information(self, "保存", "公司信息已保存，界面标题已同步更新")
        self.saved.emit()


class TeamDialog(QDialog):
    """新建 / 编辑团队对话框。"""

    def __init__(self, team: Team | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑团队" if team else "新建团队")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self._name_edit = QLineEdit(team.name if team else "")
        self._name_edit.setPlaceholderText("如：研发部 / 交付一部")
        self._desc_edit = QTextEdit()
        self._desc_edit.setPlaceholderText("可选：团队简介")
        self._desc_edit.setFixedHeight(80)
        if team:
            self._desc_edit.setPlainText(team.description)
        form.addRow("团队名称", self._name_edit)
        form.addRow("团队简介", self._desc_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate_accept(self) -> None:
        if not self._name_edit.text().strip():
            QMessageBox.warning(self, "提示", "团队名称不能为空")
            return
        self.accept()

    def get_data(self) -> dict:
        return {
            "name": self._name_edit.text().strip(),
            "description": self._desc_edit.toPlainText().strip(),
        }


class TeamMembersDialog(QDialog):
    """团队成员分配：勾选成员并为其选择团队角色（成员资格隐式授予团队全部
    项目可见性）。既有成员保留当前角色；新成员默认内置「团队成员」角色。"""

    def __init__(self, team: Team, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"分配「{team.name}」的成员")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        tip = QLabel("加入团队后，成员即可看到该团队下的全部项目；角色决定其在本团队内的权限。")
        tip.setObjectName("cardMeta")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        assigned = {m.user_id: m for m in repository.team_members_detail(team.id)}
        self._roles = repository.list_team_roles(team.id)
        default_role = next(
            (r for r in self._roles if r.is_builtin and r.name == "团队成员"),
            None)
        current_id = database.current_user_id()

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(["加入", "姓名", "团队角色"])
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.NoSelection)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        # 候选名单按 6.3 隔离（R4 唯一入口）：平台/公司管理员全量，
        # 团队管理员仅见本团队成员（分配新成员需 org.team.manage）
        for user in auth.visible_users(auth.context()):
            row = self._table.rowCount()
            self._table.insertRow(row)
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            check.setCheckState(
                Qt.Checked if user.id in assigned else Qt.Unchecked)
            self._table.setItem(row, 0, check)
            name_item = QTableWidgetItem(
                user.name + ("（我）" if user.id == current_id else ""))
            name_item.setFlags(Qt.ItemIsEnabled)
            name_item.setData(Qt.UserRole, user.id)
            self._table.setItem(row, 1, name_item)
            combo = QComboBox()
            for r in self._roles:
                combo.addItem(r.name + ("（内置）" if r.is_builtin else ""), r.id)
            member = assigned.get(user.id)
            prefer = member.role_id if member and member.role_id \
                else (default_role.id if default_role else None)
            if prefer is not None:
                idx = combo.findData(prefer)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            self._table.setCellWidget(row, 2, combo)
        layout.addWidget(self._table, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def member_ids(self) -> list[int]:
        return [
            self._table.item(i, 1).data(Qt.UserRole)
            for i in range(self._table.rowCount())
            if self._table.item(i, 0).checkState() == Qt.Checked
        ]

    def role_ids(self) -> dict[int, int]:
        """勾选成员 → 所选团队角色 id（传给 services.set_team_members）。"""
        out: dict[int, int] = {}
        for i in range(self._table.rowCount()):
            if self._table.item(i, 0).checkState() == Qt.Checked:
                uid = self._table.item(i, 1).data(Qt.UserRole)
                combo = self._table.cellWidget(i, 2)
                out[uid] = combo.currentData()
        return out


class TeamTab(QWidget):
    """团队页签（org.team.view / .manage）：团队列表 + 增删改 + 成员分配 + 项目概览。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        bar = QFrame()
        bar.setObjectName("projectBar")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(8, 6, 8, 6)
        self._hint = QLabel()
        self._hint.setObjectName("subtleLabel")
        bar_layout.addWidget(self._hint)
        bar_layout.addStretch(1)
        self._add_btn = QPushButton("新建团队")
        self._add_btn.setObjectName("primaryButton")
        self._add_btn.clicked.connect(self._add_team)
        self._edit_btn = QPushButton("编辑团队")
        self._edit_btn.clicked.connect(self._edit_team)
        self._members_btn = QPushButton("分配成员")
        self._members_btn.clicked.connect(self._assign_members)
        self._delete_btn = QPushButton("删除团队")
        self._delete_btn.clicked.connect(self._delete_team)
        for btn in (self._add_btn, self._edit_btn, self._members_btn,
                    self._delete_btn):
            bar_layout.addWidget(btn)
        layout.addWidget(bar)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["团队名称", "团队简介", "成员数", "项目数"])
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self._table.itemSelectionChanged.connect(self._update_project_overview)
        layout.addWidget(self._table, 1)

        self._projects_label = QLabel()
        self._projects_label.setObjectName("cardMeta")
        self._projects_label.setWordWrap(True)
        layout.addWidget(self._projects_label)

        self._teams: list[Team] = []

    # ---------- 对外 ----------

    def refresh(self) -> None:
        ctx = auth.context()
        # 团队管理员也可分配本团队成员（6.4 能力矩阵）；跨团队操作由服务层拒绝
        manageable = ctx.has("org.team.manage") or ctx.is_team_admin
        for btn in (self._add_btn, self._edit_btn, self._members_btn,
                    self._delete_btn):
            btn.setEnabled(manageable)
        self._hint.setText(
            "管理员可新建、编辑、删除团队并分配成员；删除团队将同时删除其下全部项目。"
            if manageable else "您没有团队管理权限，仅可查看团队列表。")
        self._teams = repository.list_teams()
        current_id = self._selected_team().id if self._selected_team() else None
        self._table.setRowCount(len(self._teams))
        for row, team in enumerate(self._teams):
            self._table.setItem(row, 0, QTableWidgetItem(team.name))
            self._table.setItem(row, 1, QTableWidgetItem(team.description or "—"))
            self._table.setItem(row, 2, QTableWidgetItem(str(team.member_count)))
            self._table.setItem(row, 3, QTableWidgetItem(str(team.project_count)))
            if team.id == current_id:
                self._table.selectRow(row)
        self._update_project_overview()

    # ---------- 内部 ----------

    def _selected_team(self) -> Team | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._teams):
            return self._teams[row]
        return None

    def _update_project_overview(self) -> None:
        """选中团队时展示其项目概览（团队项目的直接归属展示，计划书 7.2）。"""
        team = self._selected_team()
        if team is None:
            self._projects_label.setText("")
            return
        projects = repository.list_projects(
            repository.team_project_ids(team.id))
        if projects:
            names = "、".join(p.name for p in projects)
            self._projects_label.setText(f"「{team.name}」的项目（{len(projects)}）：{names}")
        else:
            self._projects_label.setText(f"「{team.name}」还没有项目")

    def _add_team(self) -> None:
        dlg = TeamDialog(parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        data = dlg.get_data()
        try:
            services.create_team(data["name"], data["description"])
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()

    def _edit_team(self) -> None:
        team = self._selected_team()
        if team is None:
            QMessageBox.information(self, "提示", "请先选择一个团队")
            return
        dlg = TeamDialog(team, self)
        if dlg.exec() != QDialog.Accepted:
            return
        data = dlg.get_data()
        try:
            services.update_team(team.id, data["name"], data["description"])
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()

    def _assign_members(self) -> None:
        team = self._selected_team()
        if team is None:
            QMessageBox.information(self, "提示", "请先选择一个团队")
            return
        dlg = TeamMembersDialog(team, self)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            services.set_team_members(
                team.id, dlg.member_ids(), dlg.role_ids())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()

    def _delete_team(self) -> None:
        team = self._selected_team()
        if team is None:
            QMessageBox.information(self, "提示", "请先选择一个团队")
            return
        answer = QMessageBox.question(
            self, "确认删除",
            f"删除团队「{team.name}」将同时删除其下 {team.project_count} 个项目"
            "及全部工作项与附件，确定？",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            services.delete_team(team.id)
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()


class RoleTab(QWidget):
    """角色权限页签（org.role.view / .manage）：团队角色区 + 平台角色区（D14）。

    团队角色区操作当前团队上下文（D5 切换器）选定的团队：左侧角色列表
    （D10 三个内置角色 + 自建角色），右侧权限点勾选树（按模块分组）。
    勾选树渲染规则（D9）：platform_only 权限点不渲染；操作者仅团队管理员时，
    其自身不持有的权限点置灰不可勾，并在区顶提示。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # ----- 团队角色区（上） -----
        self._team_hint = QLabel()
        self._team_hint.setObjectName("subtleLabel")
        self._team_hint.setWordWrap(True)
        layout.addWidget(self._team_hint)

        split = QHBoxLayout()
        left = QVBoxLayout()
        self._role_list = QListWidget()
        self._role_list.currentRowChanged.connect(self._on_role_selected)
        left.addWidget(self._role_list, 1)
        role_ops = QHBoxLayout()
        self._add_role_btn = QPushButton("新增角色")
        self._add_role_btn.clicked.connect(self._add_team_role)
        self._rename_role_btn = QPushButton("重命名")
        self._rename_role_btn.clicked.connect(self._rename_team_role)
        self._delete_role_btn = QPushButton("删除角色")
        self._delete_role_btn.clicked.connect(self._delete_team_role)
        for btn in (self._add_role_btn, self._rename_role_btn,
                    self._delete_role_btn):
            role_ops.addWidget(btn)
        role_ops.addStretch(1)
        left.addLayout(role_ops)

        right = QVBoxLayout()
        self._perm_hint = QLabel()
        self._perm_hint.setObjectName("cardMeta")
        self._perm_hint.setWordWrap(True)
        right.addWidget(self._perm_hint)
        self._perm_tree = QTreeWidget()
        self._perm_tree.setHeaderLabel("权限点")
        self._perm_tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right.addWidget(self._perm_tree, 1)
        perm_ops = QHBoxLayout()
        self._save_perm_btn = QPushButton("保存授权")
        self._save_perm_btn.clicked.connect(self._save_permissions)
        perm_ops.addStretch(1)
        perm_ops.addWidget(self._save_perm_btn)
        right.addLayout(perm_ops)

        split.addLayout(left, 2)
        split.addLayout(right, 3)
        layout.addLayout(split, 3)

        # ----- 分隔线（D14 分区） -----
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        layout.addWidget(line)

        # ----- 平台角色区（下，仅平台管理员可见） -----
        self._platform_panel = PlatformRolePanel()
        layout.addWidget(self._platform_panel, 1)

        self._team_roles: list = []
        self._perm_items: dict[str, QTreeWidgetItem] = {}

    # ---------- 对外 ----------

    def refresh(self) -> None:
        ctx = auth.context()
        # D14：平台角色区整块仅平台管理员可见
        self._platform_panel.setVisible(ctx.has("org.platform_role.manage"))
        if self._platform_panel.isVisible():
            self._platform_panel.reload()
        can_manage = ctx.has("org.role.manage") or ctx.is_team_admin
        for btn in (self._add_role_btn, self._rename_role_btn,
                    self._delete_role_btn, self._save_perm_btn):
            btn.setEnabled(False)
        if ctx.team_id is None:
            self._team_hint.setText(
                "尚未选择团队：请先在主窗口顶部的团队切换器中选择一个团队，"
                "再管理其团队角色。")
            self._perm_hint.setText("")
            self._team_roles = []
            self._perm_items = {}
            self._role_list.clear()
            self._perm_tree.clear()
            return
        self._team_roles = repository.list_team_roles(ctx.team_id)
        team = repository.get_team(ctx.team_id)
        self._team_hint.setText(f"当前团队：{team.name if team else '未知团队'}")
        self._perm_hint.setText(
            "仅可授予您自身拥有的权限。"
            if can_manage and not ctx.has("org.role.manage") else "")
        self._role_list.blockSignals(True)
        self._role_list.clear()
        for r in self._team_roles:
            tag = "（内置）" if r.is_builtin else ""
            self._role_list.addItem(f"{r.name}{tag}　{r.member_count} 名成员")
        self._role_list.blockSignals(False)
        # 先建树（全未勾选），再选中首个角色触发 _on_role_selected 回填勾选态
        self._build_perm_tree(ctx)
        if self._team_roles:
            self._role_list.setCurrentRow(0)
        else:
            self._on_role_selected()
        for btn in (self._add_role_btn, self._rename_role_btn,
                    self._delete_role_btn, self._save_perm_btn):
            btn.setEnabled(can_manage)

    # ---------- 内部 ----------

    def _selected_team_role(self):
        row = self._role_list.currentRow()
        if 0 <= row < len(self._team_roles):
            return self._team_roles[row]
        return None

    def _build_perm_tree(self, ctx) -> None:
        """按模块分组渲染权限点勾选树（D9）：platform_only 不渲染；操作者仅
        团队管理员时，自身不持有的权限点置灰不可勾。"""
        self._perm_tree.clear()
        self._perm_items = {}
        restricted = not ctx.has("org.role.manage")
        for module_key, module_name in permissions.MODULES.items():
            top = QTreeWidgetItem([module_name])
            top_font = top.font(0)
            top_font.setBold(True)
            top.setFont(0, top_font)
            for key in sorted(permissions.keys_of_module(module_key)):
                if key in permissions.platform_only_keys():
                    continue
                child = QTreeWidgetItem([permissions.label_of(key)])
                child.setData(0, Qt.UserRole, key)
                child.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                child.setCheckState(0, Qt.Unchecked)
                if restricted and key not in ctx.granted:
                    child.setFlags(child.flags() & ~Qt.ItemIsEnabled)
                top.addChild(child)
                self._perm_items[key] = child
            self._perm_tree.addTopLevelItem(top)
            top.setExpanded(True)

    def _on_role_selected(self, *_):
        role = self._selected_team_role()
        keys = set(repository.permission_keys_of_role(role.id)) if role else set()
        for key, item in self._perm_items.items():
            item.setCheckState(0, Qt.Checked if key in keys else Qt.Unchecked)

    def _save_permissions(self) -> None:
        role = self._selected_team_role()
        if role is None:
            QMessageBox.information(self, "提示", "请先选择一个团队角色")
            return
        keys = [key for key, item in self._perm_items.items()
                if item.checkState() == Qt.Checked]
        try:
            services.set_team_role_permissions(role.id, keys)
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        QMessageBox.information(self, "保存", f"角色「{role.name}」的权限已更新")
        self.refresh()

    def _add_team_role(self) -> None:
        ctx = auth.context()
        if ctx.team_id is None:
            QMessageBox.information(self, "提示", "请先在顶部切换到一个团队")
            return
        name, ok = QInputDialog.getText(self, "新增团队角色", "角色名：")
        if not ok or not name.strip():
            return
        try:
            services.create_team_role(ctx.team_id, name.strip())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()

    def _rename_team_role(self) -> None:
        role = self._selected_team_role()
        if role is None:
            QMessageBox.information(self, "提示", "请先选择一个团队角色")
            return
        name, ok = QInputDialog.getText(
            self, "重命名团队角色", "角色名：", text=role.name)
        if not ok:
            return
        try:
            services.rename_team_role(role.id, name.strip())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()

    def _delete_team_role(self) -> None:
        role = self._selected_team_role()
        if role is None:
            QMessageBox.information(self, "提示", "请先选择一个团队角色")
            return
        answer = QMessageBox.question(
            self, "确认删除",
            f"删除角色「{role.name}」？该角色下的成员将回退为默认权限（成员资格保留）。")
        if answer != QMessageBox.Yes:
            return
        try:
            services.delete_team_role(role.id)
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()


class OrgView(QWidget):
    """组织管理容器：页签按 org.*.view 权限点逐个显隐（7.2）。
    
    四页签全部不可见时显示占位提示，避免白屏（7.1 兜底原则，导航项本身
    将在 2.0.4 的导航权限管控中隐藏）。
    """

    company_updated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._tabs = QTabWidget()
        self._company_tab = CompanyInfoTab()
        self._team_tab = TeamTab()
        self._member_tab = TeamView()
        self._role_tab = RoleTab()
        self._tabs.addTab(self._company_tab, "公司信息")
        self._tabs.addTab(self._team_tab, "团队")
        self._tabs.addTab(self._member_tab, "成员账号")
        self._tabs.addTab(self._role_tab, "角色权限")
        self._company_tab.saved.connect(self.company_updated)
        layout.addWidget(self._tabs, 1)

        self._placeholder = QLabel("当前成员没有组织管理权限。")
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._placeholder.setStyleSheet("color: #7a8794; padding: 48px;")
        self._placeholder.setVisible(False)
        layout.addWidget(self._placeholder)

    def refresh(self) -> None:
        ctx = auth.context()
        any_visible = False
        for key, widget in (
            ("company", self._company_tab),
            ("team", self._team_tab),
            ("member", self._member_tab),
            ("role", self._role_tab),
        ):
            index = self._tabs.indexOf(widget)
            visible = auth.can_view_org_tab(ctx, key)
            self._tabs.setTabVisible(index, visible)
            if visible:
                any_visible = True
                widget.refresh()
        self._tabs.setVisible(any_visible)
        self._placeholder.setVisible(not any_visible)
